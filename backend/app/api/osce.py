from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.languages import ACTIVE_LANGUAGES, ACTIVE_LANGUAGE_PATTERN
from app.api.localize import LocalizedRoute
from app.core.deps import feature_required
from app.core.security import utcnow
from app.db.models import OSCEAttempt, OSCEStation, Profile, User
from app.db.session import get_db
from app.services import entitlements as ent
from app.services import osce as svc
from app.services.personalization import learner_context

NLC = chr(10)
router = APIRouter(prefix="/osce", tags=["osce"], route_class=LocalizedRoute)


class MessageIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)


class FinishIn(BaseModel):
    submission: str = Field(default="", max_length=6000)
    choices: dict[str, list[str]] | None = Field(default=None)  # the conclusion options picked at the end of a menu station: {group id: [option ids]}
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)


def _visible(user: User):
    return OSCEStation.status != "rejected" if user.role == "admin" else or_(OSCEStation.status == "approved", OSCEStation.status == "validated")


def _attempt(db: Session, user: User, aid: str) -> tuple[OSCEAttempt, OSCEStation]:
    att = db.get(OSCEAttempt, aid)
    if not att or att.user_id != user.id:
        raise HTTPException(404, "Attempt not found")
    st = db.get(OSCEStation, att.station_id)
    if not st:
        raise HTTPException(404, "Station no longer exists")
    return att, st


def _attempt_out(att: OSCEAttempt, st: OSCEStation) -> dict:
    deadline = att.created_at + timedelta(minutes=st.duration_min)
    return {
        "id": att.id, "station": svc.station_public(st), "status": att.status, "transcript": att.transcript, "started_at": att.created_at,
        "deadline": deadline, "remaining_s": max(0, int((deadline - utcnow()).total_seconds())) if att.status == "in_progress" else 0,
        "submission": att.submission, "results": att.results if att.status == "completed" else None, "score": att.score,
    }


@router.get("/stations")
def list_stations(station_type: str | None = None, specialty: str | None = None, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    stmt = select(OSCEStation).where(_visible(user), OSCEStation.language.in_(ACTIVE_LANGUAGES))
    if station_type:
        stmt = stmt.where(OSCEStation.station_type == station_type)
    if specialty:
        stmt = stmt.where(OSCEStation.specialty == specialty)
    best = {}
    for a in db.scalars(select(OSCEAttempt).where(OSCEAttempt.user_id == user.id, OSCEAttempt.status == "completed")):
        best[a.station_id] = max(best.get(a.station_id, 0), a.score or 0)
    return {"items": [{**svc.station_public(s), "best_score": best.get(s.id)} for s in db.scalars(stmt.order_by(OSCEStation.station_type, OSCEStation.title))]}


@router.post("/stations/{sid}/start", status_code=201)
def start(sid: str, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    st = db.scalar(select(OSCEStation).where(OSCEStation.id == sid, _visible(user), OSCEStation.language.in_(ACTIVE_LANGUAGES)))
    if not st:
        raise HTTPException(404, "Station not found")
    att = OSCEAttempt(user_id=user.id, station_id=st.id, transcript=[], revealed_topics=[])
    opening = svc.opening_line(st)
    if opening:
        att.transcript = [{"role": "patient", "text": opening, "topics": []}]
    db.add(att)
    db.commit()
    return _attempt_out(att, st)


@router.get("/attempts")
def attempts(limit: int = Query(20, le=100), user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    rows = db.scalars(select(OSCEAttempt).where(OSCEAttempt.user_id == user.id).order_by(OSCEAttempt.created_at.desc()).limit(limit)).all()
    titles = {s.id: s.title for s in db.scalars(select(OSCEStation).where(OSCEStation.id.in_([r.station_id for r in rows])))} if rows else {}
    return {"items": [{"id": r.id, "station_id": r.station_id, "title": titles.get(r.station_id, ""), "status": r.status, "score": r.score, "created_at": r.created_at} for r in rows]}


@router.get("/attempts/{aid}")
def get_attempt(aid: str, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    return _attempt_out(att, st)


@router.post("/attempts/{aid}/message")
def message(aid: str, body: MessageIn, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    if att.status != "in_progress":
        raise HTTPException(409, "This attempt is finished")
    if not (st.patient_state or {}).get("facts"):
        raise HTTPException(409, "This station has no interactive patient; submit a written response instead")
    ent.consume_quota(db, user, "chat")
    profile = db.get(Profile, user.id)
    out = svc.patient_reply(st, att, body.text, body.language or (profile.language if profile else "en"), learner_context(db, user.id))
    db.commit()
    return out


class ChooseIn(BaseModel):
    option_id: str = Field(min_length=1, max_length=40)
    coach: bool = False  # practice mode: a poor choice is explained at once


@router.get("/attempts/{aid}/menu")
def menu(aid: str, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    if not svc.has_menu(st):
        raise HTTPException(404, "This station has no choice menu")
    return svc.menu_public(st, att)


@router.post("/attempts/{aid}/choose")
def choose(aid: str, body: ChooseIn, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    if att.status != "in_progress":
        raise HTTPException(409, "This attempt is finished")
    if not svc.has_menu(st):
        raise HTTPException(404, "This station has no choice menu")
    try:
        out = svc.choose(st, att, body.option_id, coach=body.coach)
    except ValueError as e:
        raise HTTPException(404, str(e)) from e
    db.commit()
    return out


@router.post("/attempts/{aid}/finish")
def finish(aid: str, body: FinishIn, user: User = Depends(feature_required("osce")), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    if att.status == "completed":
        return {"results": att.results, "attempt": _attempt_out(att, st)}
    chosen = svc.conclusion_text(st, body.choices) if body.choices else ""
    att.submission = NLC.join(x for x in (chosen, body.submission) if x)
    profile = db.get(Profile, user.id)
    results = svc.mark(db, st, att, body.language or (profile.language if profile else "en"), choices=body.choices, choice_submission=bool(chosen) and not body.submission.strip())
    db.commit()
    return {"results": results, "attempt": _attempt_out(att, st)}
