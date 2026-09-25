"""Provenance: Answer -> Citation -> Passage -> Document -> Original source, for any citation the user can see."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.models import Citation, Conversation, Document, DocumentChunk, MedicalSource, Message, ResearchRun, User
from app.db.session import get_db
from app.research.repo import source_dict

router = APIRouter(prefix="/provenance", tags=["provenance"])


def _sentences_with_marker(text: str, marker: int, limit: int = 2) -> list[str]:
    parts = re.split(r"(?<=[.!?؟])\s+|\n+", text or "")
    hits = [p.strip() for p in parts if f"[S{marker}]" in p]
    return [h[:500] for h in hits[:limit]]


def _owner_ok(db: Session, cit: Citation, user: User) -> tuple[str, str, str]:
    """Return (kind, id, answer text) if the user may see this citation, else raise 404 (never reveal other users' data)."""
    if cit.message_id:
        m = db.get(Message, cit.message_id)
        conv = db.get(Conversation, m.conversation_id) if m else None
        if m and conv and (conv.user_id == user.id or user.role == "admin"):
            return "message", m.id, m.content
    if cit.research_run_id:
        run = db.get(ResearchRun, cit.research_run_id)
        if run and (run.user_id == user.id or user.role == "admin"):
            return "research", run.id, run.answer
    raise HTTPException(404, "Citation not found")


def build_chain(db: Session, cit: Citation, user: User) -> dict:
    kind, answer_id, answer_text = _owner_ok(db, cit, user)
    src = db.get(MedicalSource, cit.source_id)
    chunk = db.get(DocumentChunk, cit.chunk_id) if cit.chunk_id else None
    doc = db.get(Document, chunk.document_id) if chunk else None
    s = source_dict(src, include_abstract=True) if src else None
    if s is not None:
        s["links"] = {
            "original": src.url or "",
            "pubmed": f"https://pubmed.ncbi.nlm.nih.gov/{src.pmid}/" if src.pmid else "",
            "doi": f"https://doi.org/{src.doi}" if src.doi else "",
            "pmc": f"https://pmc.ncbi.nlm.nih.gov/articles/{src.pmcid}/" if src.pmcid else "",
        }
    return {
        "answer": {"kind": kind, "id": answer_id, "sentences": _sentences_with_marker(answer_text, cit.marker)},
        "citation": {"id": cit.id, "marker": cit.marker, "quote": cit.quote, "relevance": round(cit.relevance, 3), "cited_in_text": cit.cited_in_text, "validated": cit.validated},
        "passage": {"chunk_id": chunk.id, "ordinal": chunk.ordinal, "section": chunk.section, "text": chunk.text} if chunk else None,
        "document": (
            {"id": doc.id, "title": doc.title, "filename": doc.filename, "language": doc.language, "char_count": doc.char_count, "text_hash": doc.text_hash, "ingested_at": doc.created_at}
            if doc else None
        ),
        "source": s,
    }


@router.get("/{citation_id}")
def by_citation(citation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cit = db.get(Citation, citation_id)
    if not cit:
        raise HTTPException(404, "Citation not found")
    return build_chain(db, cit, user)


@router.get("")
def by_marker(marker: int, message_id: str | None = None, run_id: str | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if bool(message_id) == bool(run_id):
        raise HTTPException(422, "Provide exactly one of message_id or run_id")
    stmt = select(Citation).where(Citation.marker == marker)
    stmt = stmt.where(Citation.message_id == message_id) if message_id else stmt.where(Citation.research_run_id == run_id)
    cit = db.scalar(stmt)
    if not cit:
        raise HTTPException(404, "Citation not found")
    return build_chain(db, cit, user)
