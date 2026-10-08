from __future__ import annotations

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import cast, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.types import String

from app.api.localize import LocalizedRoute
from app.core.deps import feature_required
from app.db.models import Drug, MedicalSource, User
from app.db.session import get_db
from app.research import openfda
from app.research.repo import find_existing, source_dict
from app.services import translate
from app.research.source_ranking import EVIDENCE_RANK

router = APIRouter(prefix="/drugs", tags=["drugs"], route_class=LocalizedRoute)
dep = feature_required("sources")

DOSING_NOTE = "Dosing is shown only when it comes from an authoritative source. Always verify against the current national formulary or product label."


def drug_out(d: Drug, db: Session | None = None) -> dict:
    refs = []
    if db:
        ids = [r.get("source_id") for r in (d.references or []) if isinstance(r, dict) and r.get("source_id")] + [x.get("source_id") for x in (d.dosing or []) if x.get("source_id")]
        for s in db.scalars(select(MedicalSource).where(MedicalSource.id.in_(set(ids)))) if ids else []:
            refs.append(source_dict(s))
    return {
        "id": d.id, "generic_name": d.generic_name, "brand_names": d.brand_names, "drug_class": d.drug_class, "mechanism": d.mechanism, "indications": d.indications,
        "contraindications": d.contraindications, "adverse_effects": d.adverse_effects, "interactions": d.interactions, "dosing": d.dosing,
        "dosing_note": DOSING_NOTE if not d.dosing else "Dosing text below is quoted from the referenced source.", "special_populations": d.special_populations,
        "monitoring": d.monitoring, "references": refs, "status": d.status, "updated_at": d.updated_at,
    }


def _find(db: Session, q: str | None, limit: int) -> list[Drug]:
    stmt = select(Drug).where(Drug.status.in_(["approved", "imported"]))
    if q:
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Drug.generic_name).like(like), func.lower(cast(Drug.brand_names, String)).like(like), func.lower(Drug.drug_class).like(like)))
    return list(db.scalars(stmt.order_by(Drug.generic_name).limit(limit)).all())


@router.get("")
def search(request: Request, q: str | None = None, limit: int = Query(30, le=100), user: User = Depends(dep), db: Session = Depends(get_db)):
    rows = _find(db, q, limit)
    wrote_elsewhere = bool(q) and (not q.isascii() or (request.headers.get("x-content-language") or "en").lower() != "en")
    if q and not rows and wrote_elsewhere:
        # the names in the database are English (INN and brand names): "аспирин" or "أسبرين" is rendered in English once, and only when nothing matched as typed
        english = translate.to_english([q], "auto")[0].strip()
        if english and english.lower() != q.strip().lower():
            rows = _find(db, english, limit)
    return {"items": [{"id": d.id, "generic_name": d.generic_name, "brand_names": d.brand_names, "drug_class": d.drug_class, "has_dosing": bool(d.dosing), "status": d.status} for d in rows]}


@router.get("/{drug_id}")
def get_drug(drug_id: str, user: User = Depends(dep), db: Session = Depends(get_db)):
    d = db.get(Drug, drug_id)
    if not d or d.status == "rejected":
        raise HTTPException(404, "Drug not found")
    return drug_out(d, db)


@router.post("/import")
def import_from_label(name: str = Query(min_length=3, max_length=80), user: User = Depends(dep), db: Session = Depends(get_db)):
    """Fetch the official FDA label for a drug and store it as a structured, source-referenced record."""
    try:
        lab = openfda.lookup_label(name)
    except httpx.HTTPError as e:
        raise HTTPException(502, f"openFDA is unavailable: {type(e).__name__}") from e
    if not lab:
        raise HTTPException(404, "No FDA label found for that name")
    existing = db.scalar(select(Drug).where(Drug.generic_name == lab["generic_name"]))
    src = find_existing(db, url=lab["label_url"])
    if not src:
        src = MedicalSource(
            title=f"{(lab['brand_names'] or [lab['generic_name'].title()])[0]} ({lab['generic_name']}) — FDA drug label", source_type="drug_label", evidence_rank=EVIDENCE_RANK["drug_label"],
            authority_tier=1, authority_score=1.0, publisher="US FDA / DailyMed", domain="dailymed.nlm.nih.gov", url=lab["label_url"], published_date=lab["effective_date"], origin="web",
            abstract=lab["sections"].get("indications", "")[:1500], extra={"set_id": lab["set_id"], "manufacturer": lab["manufacturer"]},
        )
        db.add(src)
        db.flush()
    s = lab["sections"]
    fields = {
        "brand_names": lab["brand_names"], "drug_class": lab["drug_class"], "mechanism": s.get("mechanism", ""), "indications": [s["indications"]] if s.get("indications") else [],
        "contraindications": [s["contraindications"]] if s.get("contraindications") else [], "adverse_effects": [s["adverse_effects"]] if s.get("adverse_effects") else [],
        "interactions": [s["interactions"]] if s.get("interactions") else [], "dosing": [{"text": s["dosing"], "source_id": src.id, "population": "as per label"}] if s.get("dosing") else [],
        "special_populations": {k: s[k] for k in ("pregnancy", "pediatric", "geriatric", "renal") if s.get(k)}, "references": [{"source_id": src.id, "title": src.title, "url": src.url}],
    }
    if s.get("boxed_warning"):
        fields["monitoring"] = [f"BOXED WARNING: {s['boxed_warning']}"]
    if existing and existing.status == "approved":
        return {"drug": drug_out(existing, db), "imported": False, "note": "A curated record already exists; showing it."}
    if existing:
        for k, v in fields.items():
            setattr(existing, k, v)
        d = existing
    else:
        d = Drug(generic_name=lab["generic_name"], status="imported", **fields)
        db.add(d)
    db.commit()
    return {"drug": drug_out(d, db), "imported": True}
