"""Persistence helpers for medical sources: dedupe, authority assignment and serialization."""

from __future__ import annotations

import re

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.models import MedicalSource
from app.research.literature import LiteratureRecord
from app.research.source_ranking import EVIDENCE_LABELS, EVIDENCE_RANK, domain_of, publication_quality, tier_score
from app.research.source_registry import classify_source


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


def classify_record(rec: LiteratureRecord) -> tuple[int, float, str, str]:
    """(tier, authority score, source kind, country) for a retrieved record. The evidence type is classified separately."""
    etype = rec.evidence_type
    cls = classify_source(rec.url)
    if rec.origin in ("pubmed", "europepmc"):
        tier, kind = (1, "journal") if etype == "guideline" else (2, "journal")  # indexed, peer-reviewed literature
        score = 0.95 if tier == 1 else tier_score(2)
    elif rec.origin == "openalex":
        q = publication_quality(journal=rec.journal, publisher=rec.publisher, origin="openalex", evidence_type=etype)
        tier = 2 if q >= 1.0 else 3  # scholarly index: recognised journals rank higher, unknown journals stay at tier 3
        kind, score = "journal", tier_score(tier)
    else:  # who_iris, web, import: the domain registry decides; unlisted domains stay tier 5
        tier, score = cls.tier, cls.score
        kind = rec.source_kind or (cls.kind if cls.matched else "other")
    return tier, score, rec.source_kind or kind, rec.country or cls.country


def upsert_from_record(db: Session, rec: LiteratureRecord) -> MedicalSource:
    doi = normalize_doi(rec.doi)
    existing = find_existing(db, pmid=rec.pmid, doi=doi, url=rec.url)
    etype = rec.evidence_type
    tier, score, kind, country = classify_record(rec)
    if existing:
        # refresh sparse fields only; keep admin edits
        if not existing.abstract and rec.abstract:
            existing.abstract = rec.abstract
        for attr in ("pmcid", "updated_date", "country"):
            if not getattr(existing, attr) and getattr(rec, attr, ""):
                setattr(existing, attr, getattr(rec, attr))
        db.flush()
        return existing
    src = MedicalSource(
        title=rec.title[:2000], source_type=etype, evidence_rank=EVIDENCE_RANK.get(etype, 0), authority_tier=tier,
        authority_score=score, publisher=rec.publisher or "", domain=domain_of(rec.url), url=rec.url, doi=doi, pmid=rec.pmid,
        pmcid=rec.pmcid, authors=rec.authors[:40], journal=rec.journal[:300], published_date=rec.published_date[:20], updated_date=rec.updated_date[:20],
        abstract=rec.abstract, language=(rec.language or "en")[:8], origin=rec.origin, is_trusted=tier <= 3, source_kind=kind, country=country[:8],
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
        "updated_date": s.updated_date,
        "retrieved_at": s.retrieved_at.isoformat() if s.retrieved_at else "",
        "language": s.language,
        "country": s.country,
        "source_kind": s.source_kind,
        "evidence_type": s.source_type,
        "pmcid": s.pmcid,
        "url": s.url,
        "doi": s.doi,
        "pmid": s.pmid,
        "origin": s.origin,
        "is_trusted": s.is_trusted,
    }
    if include_abstract:
        d["abstract"] = s.abstract
    return d
