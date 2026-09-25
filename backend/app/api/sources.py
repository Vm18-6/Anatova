from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.deps import feature_required
from app.db.models import Citation, DocumentChunk, MedicalSource, User
from app.db.session import get_db
from app.research.repo import source_dict
from app.research.source_ranking import EVIDENCE_LABELS

router = APIRouter(prefix="/sources", tags=["sources"])
dep = feature_required("sources")


@router.get("")
def list_sources(
    q: str | None = None, source_type: str | None = None, max_tier: int | None = Query(None, ge=1, le=5), origin: str | None = None,
    limit: int = Query(30, le=100), offset: int = 0, user: User = Depends(dep), db: Session = Depends(get_db),
):
    stmt = select(MedicalSource)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(MedicalSource.title.ilike(like), MedicalSource.publisher.ilike(like), MedicalSource.journal.ilike(like), MedicalSource.pmid == q.strip()))
    if source_type:
        stmt = stmt.where(MedicalSource.source_type == source_type)
    if max_tier:
        stmt = stmt.where(MedicalSource.authority_tier <= max_tier)
    if origin:
        stmt = stmt.where(MedicalSource.origin == origin)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(MedicalSource.authority_tier, MedicalSource.evidence_rank.desc(), MedicalSource.published_date.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "items": [source_dict(s) for s in rows], "evidence_types": EVIDENCE_LABELS}


@router.get("/{source_id}")
def get_source(source_id: str, user: User = Depends(dep), db: Session = Depends(get_db)):
    s = db.get(MedicalSource, source_id)
    if not s:
        raise HTTPException(404, "Source not found")
    chunks = db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == s.id).order_by(DocumentChunk.ordinal).limit(4)).all()
    cited = db.scalar(select(func.count()).select_from(Citation).where(Citation.source_id == s.id)) or 0
    return {**source_dict(s, include_abstract=True), "excerpts": [c.text[:600] for c in chunks], "times_cited": cited, "pmcid": s.pmcid, "retrieved_at": s.retrieved_at}
