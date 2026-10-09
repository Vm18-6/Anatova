"""Ingestion: text -> clean -> chunk -> metadata -> embed -> vector store."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.embeddings import embed_texts, get_embedder
from app.core.config import settings
from app.core.security import new_id
from app.db.models import ChunkVector, Document, DocumentChunk, MedicalSource
from app.rag import index as rag_index
from app.rag.textproc import chunk_text, clean_text

logger = logging.getLogger("anatova.rag")


@dataclass
class IngestResult:
    document: Document
    chunks: int
    skipped_duplicate: bool = False
    embedder: str = ""
    warnings: list[str] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)


def embed_chunks(db: Session, chunk_ids: list[str]) -> str:
    """Embed many chunks in as few provider calls as possible (used to batch live-retrieved records)."""
    if not chunk_ids:
        return ""
    rows = db.execute(select(DocumentChunk.id, DocumentChunk.text, DocumentChunk.section).where(DocumentChunk.id.in_(chunk_ids))).all()
    step = 8 if get_embedder().provider == "ollama" else max(1, settings.EMBED_BATCH_SIZE)
    model_id = ""
    for i in range(0, len(rows), step):
        batch = rows[i : i + step]
        mat, emb = embed_texts([f"{s}\n{t}" if s else t for _, t, s in batch])
        store_vectors(db, [r[0] for r in batch], mat, emb.id)
        model_id = emb.id
        rag_index.invalidate()
    return model_id


def chunk_meta(source: MedicalSource | None, doc: Document) -> dict:
    return {
        "subject_id": doc.subject_id,
        "topic_id": doc.topic_id,
        "language": doc.language,
        "visibility": doc.visibility,
        "owner_id": doc.owner_id,
        "source_id": source.id if source else None,
        "source_type": source.source_type if source else "other",
        "authority_tier": source.authority_tier if source else 5,
        "published_date": source.published_date if source else "",
        # a summary that still needs a physician (the high-risk drug topics) is kept out of retrieval until it is approved
        "review_hold": bool(source and (source.extra or {}).get("review_status") == "medical_review_required"),
    }


def store_vectors(db: Session, chunk_ids: list[str], mat: np.ndarray, model: str) -> None:
    eng = rag_index.vector_engine()
    rows = [
        {"chunk_id": cid, "model": model, "dim": int(mat.shape[1]), "vector": mat[i].astype(np.float32).tobytes()}
        for i, cid in enumerate(chunk_ids)
    ]
    with eng.begin() as conn:
        conn.execute(delete(ChunkVector).where(ChunkVector.chunk_id.in_(chunk_ids), ChunkVector.model == model))
        conn.execute(ChunkVector.__table__.insert(), rows)


def ingest_text(
    db: Session,
    *,
    title: str,
    text: str,
    source: MedicalSource | None = None,
    owner_id: str | None = None,
    subject_id: str | None = None,
    topic_id: str | None = None,
    language: str = "en",
    visibility: str = "global",
    filename: str = "",
    mime_type: str = "text/plain",
    embed: bool = True,
) -> IngestResult:
    cleaned = clean_text(text)
    if len(cleaned) < 30:
        raise ValueError("Document contains too little extractable text.")
    text_hash = hashlib.sha256(cleaned.encode()).hexdigest()
    existing = db.scalar(
        select(Document).where(Document.text_hash == text_hash, Document.owner_id == owner_id, Document.visibility == visibility)
    )
    if existing:
        return IngestResult(existing, len(existing.chunks), skipped_duplicate=True)

    doc = Document(
        id=new_id(), source_id=source.id if source else None, owner_id=owner_id, subject_id=subject_id, topic_id=topic_id,
        title=title[:1000], filename=filename[:255], mime_type=mime_type, text_hash=text_hash, char_count=len(cleaned),
        status="processing", visibility=visibility, language=language,
    )
    db.add(doc)
    db.flush()
    meta = chunk_meta(source, doc)
    pieces = chunk_text(cleaned)
    chunks = []
    for i, p in enumerate(pieces):
        chunks.append(
            DocumentChunk(
                id=new_id(), document_id=doc.id, source_id=doc.source_id, ordinal=i, text=p["text"], section=p["section"][:200],
                token_count=max(1, len(p["text"]) // 4), meta=dict(meta),
            )
        )
    db.add_all(chunks)
    db.commit()  # chunks must be durable before vectors are written (vector store may be a separate database)
    result = IngestResult(doc, len(chunks), chunk_ids=[c.id for c in chunks])
    if embed and chunks:
        try:
            mat, emb = embed_texts([f"{title}\n{c.section}\n{c.text}" if c.ordinal == 0 else f"{c.section}\n{c.text}" for c in chunks])
            store_vectors(db, [c.id for c in chunks], mat, emb.id)
            result.embedder = emb.id
        except Exception as e:  # noqa: BLE001 - keep the document searchable lexically
            logger.exception("embedding failed for %s", title)
            result.warnings.append(f"embedding failed: {e}; document is keyword-searchable only")
    doc.status = "ready"
    db.commit()
    rag_index.invalidate()
    return result


def delete_document(db: Session, doc: Document) -> None:
    chunk_ids = list(db.scalars(select(DocumentChunk.id).where(DocumentChunk.document_id == doc.id)))
    if chunk_ids:
        with rag_index.vector_engine().begin() as conn:
            conn.execute(delete(ChunkVector).where(ChunkVector.chunk_id.in_(chunk_ids)))
    db.delete(doc)
    db.commit()
    rag_index.invalidate()


def sync_source_meta(db: Session, source: MedicalSource) -> None:
    """Propagate edited source authority/type into chunk metadata used for filtering."""
    for ch in db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == source.id)):
        m = dict(ch.meta or {})
        m.update(source_type=source.source_type, authority_tier=source.authority_tier, published_date=source.published_date)
        ch.meta = m
    db.commit()
    rag_index.invalidate()


def reindex_missing(db: Session, limit: int = 2000) -> dict:
    """Embed chunks that lack a vector for the active embedder (e.g. after switching embedding models)."""
    emb = get_embedder(refresh=True)
    with rag_index.vector_engine().connect() as conn:
        have = set(conn.scalars(select(ChunkVector.chunk_id).where(ChunkVector.model == emb.id)))
    todo = [c for c in db.execute(select(DocumentChunk.id, DocumentChunk.text, DocumentChunk.section)).all() if c[0] not in have][:limit]
    done = 0
    step = 8 if emb.provider == "ollama" else max(1, settings.EMBED_BATCH_SIZE)  # a CPU-bound local model must stay under the request timeout
    for i in range(0, len(todo), step):
        batch = todo[i : i + step]
        mat, used = embed_texts([f"{s}\n{t}" for _, t, s in batch])
        if used.id != emb.id:
            break
        store_vectors(db, [c[0] for c in batch], mat, emb.id)
        done += len(batch)
    rag_index.invalidate()
    return {"embedder": emb.id, "embedded": done, "remaining": max(0, len(todo) - done)}
