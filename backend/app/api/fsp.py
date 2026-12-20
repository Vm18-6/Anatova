"""German doctor conversations ("FSP"-style practice): list, start, answer a step, finish.

A plain router (not LocalizedRoute): the content is German with its own English and Arabic glosses and must never go through the translation layer."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.core.security import utcnow
from app.core.languages import ACTIVE_LANGUAGES
from app.db.models import FspAttempt, User
from app.db.session import get_db
from app.services import entitlements as ent
from app.services import fsp as svc

router = APIRouter(prefix="/fsp", tags=["fsp"])


def _station_or_404(db: Session, user: User, station_id: str, *, historical: bool = False) -> dict:
    st = svc.get_station(db, station_id, include_unpublished=user.role == "admin")
    if not st or (not historical and st["lang"] not in ACTIVE_LANGUAGES):
        raise HTTPException(404, "Station not found")
    return st


def _attempt(db: Session, user: User, aid: str) -> tuple[FspAttempt, dict]:
    att = db.get(FspAttempt, aid)
    if not att or att.user_id != user.id:
        raise HTTPException(404, "Attempt not found")
    return att, _station_or_404(db, user, att.station_id, historical=True)


@router.get("/stations")
def stations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(FspAttempt.station_id, func.max(FspAttempt.score)).where(FspAttempt.user_id == user.id, FspAttempt.status == "completed").group_by(FspAttempt.station_id))
    return {"items": [s for s in svc.listing(db, {sid: sc for sid, sc in rows if sc is not None}, ent.has_feature(db, user, "fsp")) if s["lang"] in ACTIVE_LANGUAGES]}


@router.post("/stations/{station_id}/start", status_code=201)
def start(station_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    st = _station_or_404(db, user, station_id)
    if not st["free"]:
        ent.require_feature(db, user, "fsp")
    att = FspAttempt(user_id=user.id, station_id=station_id, answers={})
    db.add(att)
    db.commit()
    return {"attempt_id": att.id, "station": svc.public_station(st, att)}


class AnswerIn(BaseModel):
    step: int = Field(ge=0, le=60)
    option: str = Field(min_length=4, max_length=16)
    coach: bool = True  # practice mode: the reason is shown at once


@router.post("/attempts/{aid}/answer")
def answer(aid: str, body: AnswerIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    if att.status != "in_progress":
        raise HTTPException(409, "This attempt is finished")
    try:
        out = svc.answer(st, att, body.step, body.option)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return out if body.coach else {"step": body.step, "recorded": True}


@router.post("/attempts/{aid}/finish")
def finish(aid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    res = svc.result(st, att)
    if att.status != "completed":
        att.status, att.score, att.finished_at = "completed", res["score"], utcnow()
        db.commit()
    return {"results": res, "station_id": att.station_id}


@router.get("/attempts/{aid}")
def get_attempt(aid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    att, st = _attempt(db, user, aid)
    return {"attempt_id": att.id, "status": att.status, "answers": att.answers, "station": svc.public_station(st, att), "results": svc.result(st, att) if att.status == "completed" else None}
