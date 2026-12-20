from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.languages import ACTIVE_LANGUAGES, ACTIVE_LANGUAGE_PATTERN
from app.api.localize import LocalizedRoute
from app.core.deps import feature_required
from app.db.models import CaseAttempt, ClinicalCase, Profile, User
from app.db.session import get_db
from app.services import cases as svc
from app.services import entitlements as ent
from app.services import translate
from app.services.personalization import learner_context

router = APIRouter(tags=["cases"], route_class=LocalizedRoute)


def _visible(user: User):
    if user.role == "admin":
        return ClinicalCase.status != "rejected"
    return or_(ClinicalCase.status == "approved", ClinicalCase.status == "validated")


def _case_meta(c: ClinicalCase) -> dict:
    p = c.data.get("patient", {})
    return {"id": c.id, "title": c.title, "specialty": c.specialty, "difficulty": c.difficulty, "language": c.language, "subject_id": c.subject_id, "patient": {"age": p.get("age"), "sex": p.get("sex")}, "status": c.status}


def _attempt(db: Session, user: User, aid: str) -> tuple[CaseAttempt, ClinicalCase]:
    att = db.get(CaseAttempt, aid)
    if not att or att.user_id != user.id:
        raise HTTPException(404, "Attempt not found")
    case = db.get(ClinicalCase, att.case_id)
    if not case:
        raise HTTPException(404, "Case no longer exists")
    return att, case


class AskIn(BaseModel):
    item_id: str | None = Field(default=None, max_length=40)
    text: str | None = Field(default=None, max_length=300)


class DifferentialIn(BaseModel):
    entries: list[str] = Field(min_length=1, max_length=10)


class TextIn(BaseModel):
    text: str = Field(min_length=2, max_length=4000)


class TutorIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)


@router.get("/cases")
def list_cases(specialty: str | None = None, difficulty: int | None = None, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    stmt = select(ClinicalCase).where(_visible(user), ClinicalCase.language.in_(ACTIVE_LANGUAGES))
    if specialty:
        stmt = stmt.where(ClinicalCase.specialty == specialty)
    if difficulty:
        stmt = stmt.where(ClinicalCase.difficulty == difficulty)
    rows = db.scalars(stmt.order_by(ClinicalCase.title)).all()
    done = {a.case_id: a.score for a in db.scalars(select(CaseAttempt).where(CaseAttempt.user_id == user.id, CaseAttempt.status == "completed"))}
    return {"items": [{**_case_meta(c), "best_score": done.get(c.id)} for c in rows]}


@router.post("/cases/{case_id}/start", status_code=201)
def start_case(case_id: str, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    case = db.scalar(select(ClinicalCase).where(ClinicalCase.id == case_id, _visible(user), ClinicalCase.language.in_(ACTIVE_LANGUAGES)))
    if not case:
        raise HTTPException(404, "Case not found")
    att = CaseAttempt(user_id=user.id, case_id=case.id, state=svc.new_state())
    db.add(att)
    db.commit()
    return svc.learner_view(case, att)


@router.get("/case-attempts")
def my_attempts(limit: int = Query(20, le=100), user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    rows = db.scalars(select(CaseAttempt).where(CaseAttempt.user_id == user.id).order_by(CaseAttempt.created_at.desc()).limit(limit)).all()
    titles = {c.id: c.title for c in db.scalars(select(ClinicalCase).where(ClinicalCase.id.in_([r.case_id for r in rows])))} if rows else {}
    return {"items": [{"id": r.id, "case_id": r.case_id, "title": titles.get(r.case_id, ""), "status": r.status, "score": r.score, "stage_index": r.stage_index, "created_at": r.created_at} for r in rows]}


@router.get("/case-attempts/{aid}")
def get_attempt(aid: str, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    return svc.learner_view(case, att)


def _lang(request: Request, db: Session, user: User) -> str:
    """The language the learner writes in: what the web app sends (X-Content-Language), else the profile."""
    h = (request.headers.get("x-content-language") or "").strip().lower()
    if h in translate.TARGET_LANGS:
        return h
    p = db.get(Profile, user.id)
    return p.language if p and p.language in translate.TARGET_LANGS else "en"


def _english(request: Request, db: Session, user: User, texts: list[str]) -> list[str] | None:
    """The learner's free text in English, for matching against the authored English keywords (None when they write English)."""
    lang = _lang(request, db, user)
    return translate.to_english(texts, lang) if lang != "en" else None


def _wrap(fn):
    try:
        return fn()
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/case-attempts/{aid}/history")
def ask_history(aid: str, body: AskIn, request: Request, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    en = _english(request, db, user, [body.text])[0] if body.text and not body.item_id and _lang(request, db, user) != "en" else None
    out = _wrap(lambda: svc.ask_history(case, att, body.item_id, body.text, en))
    db.commit()
    return out


@router.post("/case-attempts/{aid}/examination")
def examine(aid: str, body: AskIn, request: Request, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    en = _english(request, db, user, [body.text])[0] if body.text and not body.item_id and _lang(request, db, user) != "en" else None
    out = _wrap(lambda: svc.reveal_item(case, att, "examination", body.item_id, body.text, en))
    db.commit()
    return out


@router.post("/case-attempts/{aid}/investigations")
def investigate(aid: str, body: AskIn, request: Request, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    en = _english(request, db, user, [body.text])[0] if body.text and not body.item_id and _lang(request, db, user) != "en" else None
    out = _wrap(lambda: svc.reveal_item(case, att, "investigations", body.item_id, body.text, en))
    db.commit()
    return out


@router.post("/case-attempts/{aid}/differential")
def differential(aid: str, body: DifferentialIn, request: Request, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    out = _wrap(lambda: svc.submit_differential(case, att, body.entries, _english(request, db, user, body.entries)))
    db.commit()
    return out


@router.post("/case-attempts/{aid}/diagnosis")
def diagnosis(aid: str, body: TextIn, request: Request, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    en = _english(request, db, user, [body.text])
    out = _wrap(lambda: svc.submit_diagnosis(case, att, body.text, en[0] if en else None))
    db.commit()
    return out


@router.post("/case-attempts/{aid}/management")
def management(aid: str, body: TextIn, request: Request, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    en = _english(request, db, user, [body.text])
    out = _wrap(lambda: svc.submit_management(case, att, body.text, en[0] if en else None))
    db.commit()
    return out


class AdvanceIn(BaseModel):
    note: str | None = Field(default=None, max_length=1500)  # the learner's first impression, written at the presentation stage (not marked)


@router.post("/case-attempts/{aid}/advance")
def advance(aid: str, body: AdvanceIn | None = None, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    _wrap(lambda: svc.advance(case, att, body.note if body else None))
    db.commit()
    return svc.learner_view(case, att)


@router.post("/case-attempts/{aid}/finish")
def finish(aid: str, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    final = svc.finish(db, case, att)
    db.commit()
    return {"final": final, "attempt": svc.learner_view(case, att)}


@router.post("/case-attempts/{aid}/tutor")
def tutor(aid: str, body: TutorIn, user: User = Depends(feature_required("cases")), db: Session = Depends(get_db)):
    att, case = _attempt(db, user, aid)
    ent.consume_quota(db, user, "chat")
    profile = db.get(Profile, user.id)
    return svc.tutor_reply(db, case, att, body.message, body.language or (profile.language if profile else "en"), learner_context(db, user.id))
