"""Persistence helpers for medical sources: dedupe, authority assignment and serialization."""

from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import MedicalSource
from app.research.literature import LiteratureRecord
from app.research.source_ranking import EVIDENCE_LABELS, EVIDENCE_RANK, classify_domain, domain_of, tier_score


def normalize_doi(doi: str) -> str:
    return re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", (doi or "").strip(), flags=re.I).lower()


def find_existing(db: Session, *, pmid: str = "", doi: str = "", url: str = "") -> MedicalSource | None:
    conds = []
    if pmid:
        conds.append(MedicalSource.pmid == pmid)
    if doi:
        conds.append(MedicalSource.doi == normalize_doi(doi))
    if url:
        conds.append(MedicalSource.url == url)
    if not conds:
        return None
    return db.scalar(select(MedicalSource).where(or_(*conds)).limit(1))


def upsert_from_record(db: Session, rec: LiteratureRecord) -> MedicalSource:
    doi = normalize_doi(rec.doi)
    existing = find_existing(db, pmid=rec.pmid, doi=doi, url=rec.url)
    etype = rec.evidence_type
    if rec.origin in ("pubmed", "europepmc"):
        tier, score = 2, tier_score(2)  # indexed, peer-reviewed literature
        if etype == "guideline":
            tier, score = 1, 0.95
    else:
        tier, score, _ = classify_domain(rec.url)
    if existing:
        # refresh sparse fields only; keep admin edits
        if not existing.abstract and rec.abstract:
            existing.abstract = rec.abstract
        db.flush()
        return existing
    src = MedicalSource(
        title=rec.title[:2000], source_type=etype, evidence_rank=EVIDENCE_RANK.get(etype, 0), authority_tier=tier,
        authority_score=score, publisher=rec.publisher or "", domain=domain_of(rec.url), url=rec.url, doi=doi, pmid=rec.pmid,
        pmcid=rec.pmcid, authors=rec.authors[:40], journal=rec.journal[:300], published_date=rec.published_date[:20],
        abstract=rec.abstract, language=rec.language or "en", origin=rec.origin, is_trusted=tier <= 3,
        extra={"pub_types": rec.pub_types},
    )
    db.add(src)
    db.flush()
    return src


def source_dict(s: MedicalSource, *, include_abstract: bool = False) -> dict:
    d = {
        "id": s.id,
        "title": s.title,
        "source_type": s.source_type,
        "evidence_label": EVIDENCE_LABELS.get(s.source_type, s.source_type),
        "evidence_rank": s.evidence_rank,
        "authority_tier": s.authority_tier,
        "authority_score": round(s.authority_score, 2),
        "publisher": s.publisher,
        "journal": s.journal,
        "authors": (s.authors or [])[:8],
        "published_date": s.published_date,
        "url": s.url,
        "doi": s.doi,
        "pmid": s.pmid,
        "origin": s.origin,
        "is_trusted": s.is_trusted,
    }
    if include_abstract:
        d["abstract"] = s.abstract
    return d
