"""In-process corpus snapshot: BM25 inverted index + dense vectors, with metadata filtering."""

from __future__ import annotations

import logging
import math
import threading
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import session as dbsession
from app.db.models import ChunkVector, DocumentChunk
from app.rag.textproc import tokenize

logger = logging.getLogger("anatova.rag")


@dataclass
class Snapshot:
    stamp: tuple = (-1, -1)
    ids: list[str] = field(default_factory=list)
    texts: list[str] = field(default_factory=list)
    sections: list[str] = field(default_factory=list)
    doc_ids: list[str] = field(default_factory=list)
    source_ids: list[str | None] = field(default_factory=list)
    meta: list[dict] = field(default_factory=list)
    inv: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    doc_len: np.ndarray = field(default_factory=lambda: np.zeros(0, dtype=np.float32))
    avgdl: float = 1.0
    pos: dict[str, int] = field(default_factory=dict)
    vecs: dict[str, tuple[np.ndarray, np.ndarray]] = field(default_factory=dict)  # model -> (row idx, matrix)


_snap = Snapshot()
_lock = threading.RLock()
_dirty = True


def invalidate() -> None:
    global _dirty
    _dirty = True


def _stamp(db: Session) -> tuple[int, int]:
    n_chunks = db.scalar(select(func.count()).select_from(DocumentChunk)) or 0
    with _vector_conn() as vc:
        n_vecs = vc.scalar(select(func.count()).select_from(ChunkVector)) or 0
    return int(n_chunks), int(n_vecs)


_vector_engine = None


def vector_engine():
    """Engine for the vector store (may be a separate database via VECTOR_DATABASE_URL)."""
    global _vector_engine
    if _vector_engine is None:
        if settings.vector_url == settings.DATABASE_URL:
            _vector_engine = dbsession.engine
        else:
            _vector_engine = dbsession.make_engine(settings.vector_url)
            ChunkVector.__table__.create(_vector_engine, checkfirst=True)
    return _vector_engine


def reset_vector_engine() -> None:
    global _vector_engine
    _vector_engine = None


def _vector_conn():
    return vector_engine().connect()


def get_snapshot(db: Session) -> Snapshot:
    global _snap, _dirty
    with _lock:
        stamp = _stamp(db)
        if not _dirty and stamp == _snap.stamp:
            return _snap
        _snap = _build(db, stamp)
        _dirty = False
        return _snap


def _build(db: Session, stamp: tuple[int, int]) -> Snapshot:
    s = Snapshot(stamp=stamp)
    rows = db.execute(
        select(DocumentChunk.id, DocumentChunk.text, DocumentChunk.section, DocumentChunk.document_id, DocumentChunk.source_id, DocumentChunk.meta)
    ).all()
    inv: dict[str, list[tuple[int, int]]] = defaultdict(list)
    lens = []
    for i, (cid, text, section, did, sid, meta) in enumerate(rows):
        s.ids.append(cid)
        s.texts.append(text)
        s.sections.append(section or "")
        s.doc_ids.append(did)
        s.source_ids.append(sid)
        s.meta.append(meta or {})
        s.pos[cid] = i
        toks = tokenize(f"{section or ''} {text}", (meta or {}).get("language"))
        lens.append(len(toks))
        tf: dict[str, int] = defaultdict(int)
        for t in toks:
            tf[t] += 1
        for t, c in tf.items():
            inv[t].append((i, c))
    s.inv = dict(inv)
    s.doc_len = np.array(lens, dtype=np.float32) if lens else np.zeros(0, dtype=np.float32)
    s.avgdl = float(s.doc_len.mean()) if len(lens) else 1.0

    by_model: dict[str, tuple[list[int], list[np.ndarray]]] = {}
    with _vector_conn() as vc:
        for cid, model, dim, blob in vc.execute(select(ChunkVector.chunk_id, ChunkVector.model, ChunkVector.dim, ChunkVector.vector)):
            idx = s.pos.get(cid)
            if idx is None:
                continue
            arr = np.frombuffer(blob, dtype=np.float32)
            if arr.shape[0] != dim:
                continue
            ids, vs = by_model.setdefault(model, ([], []))
            ids.append(idx)
            vs.append(arr)
    for model, (ids, vs) in by_model.items():
        s.vecs[model] = (np.array(ids, dtype=np.int64), np.vstack(vs))
    logger.info("corpus snapshot built: %d chunks, models=%s", len(s.ids), list(s.vecs))
    return s


def match_filter(meta: dict, f: dict | None) -> bool:
    vis = meta.get("visibility", "global")
    if vis != "global" and (not f or meta.get("owner_id") != f.get("user_id")):
        return False
    if meta.get("review_hold") and settings.HOLD_UNREVIEWED_SOURCES:
        return False
    if not f:
        return True
    for key in ("subject_id", "topic_id", "language"):
        want = f.get(key)
        if want and meta.get(key) != want:
            return False
    if f.get("languages") and (meta.get("language") or "en") not in f["languages"]:
        return False
    if f.get("source_types") and meta.get("source_type") not in f["source_types"]:
        return False
    if f.get("source_ids") and meta.get("source_id") not in f["source_ids"]:
        return False
    if f.get("max_tier") and meta.get("authority_tier", 5) > f["max_tier"]:
        return False
    return True


def bm25_search(s: Snapshot, query: str, k: int = 30, filt: dict | None = None, lang: str | None = None) -> list[tuple[int, float]]:
    q = list(dict.fromkeys(tokenize(query, lang)))
    if not q or not s.ids:
        return []
    n = len(s.ids)
    scores: dict[int, float] = defaultdict(float)
    k1, b = 1.4, 0.75
    for t in q:
        postings = s.inv.get(t)
        if not postings:
            continue
        idf = math.log(1 + (n - len(postings) + 0.5) / (len(postings) + 0.5))
        for i, tf in postings:
            dl = s.doc_len[i]
            scores[i] += idf * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / s.avgdl))
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    out = []
    for i, sc in ranked:
        if match_filter(s.meta[i], filt):
            out.append((i, float(sc)))
            if len(out) >= k:
                break
    return out


def vector_search(s: Snapshot, qvec: np.ndarray, model: str, k: int = 30, filt: dict | None = None) -> list[tuple[int, float]]:
    entry = s.vecs.get(model)
    if entry is None:
        return []
    idx, mat = entry
    if mat.shape[1] != qvec.shape[-1]:
        return []
    sims = mat @ qvec.reshape(-1)
    order = np.argsort(-sims)
    out = []
    for j in order:
        i = int(idx[j])
        if match_filter(s.meta[i], filt):
            out.append((i, float(sims[j])))
            if len(out) >= k:
                break
    return out


def has_vectors(s: Snapshot, model: str) -> bool:
    return model in s.vecs and len(s.vecs[model][0]) > 0
