"""The case of the day: one clinical question a day (the same for everyone), three minutes, with a streak of days in a row.

The question is chosen from the approved English questions by the date alone (no model, no quota). A learner answers once a day; the answer feeds the progress and the
mistake notebook like any other practice. The streak counts consecutive UTC days with an answer, ending today, or yesterday while today's is still open.
"""

from __future__ import annotations

import random
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.localize import LocalizedRoute
from app.api.mcq import question_out
from app.core.deps import feature_required
from app.core.security import utcnow
from app.db.models import DailyAnswer, Question, QuestionAttempt, User
from app.db.session import get_db
from app.services import progress as prog

router = APIRouter(prefix="/daily", tags=["daily"], route_class=LocalizedRoute)

MIN_QUESTIONS = 5
LONG_STEM = 140  # a stem this long is a clinical vignette: preferred for a "case"


def today() -> date:
    return utcnow().date()


def question_of(db: Session, day: date) -> Question | None:
    qs = list(db.scalars(select(Question).where(Question.status == "approved", Question.language == "en").order_by(Question.id)))
    if len(qs) < MIN_QUESTIONS:
        return None
    vignettes = [q for q in qs if len(q.stem) >= LONG_STEM]
    pool = vignettes if len(vignettes) >= MIN_QUESTIONS else qs
    return random.Random(f"daily:{day.isoformat()}").choice(pool)


def streaks(days: set[date], now: date) -> tuple[int, int]:
    """(current, best) streak in days. The current streak survives until the end of the day after the last answer."""
    if not days:
        return 0, 0
    best = run = 0
    prev: date | None = None
    for d in sorted(days):
        run = run + 1 if prev and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    last = max(days)
    current = 0
    if now - last <= timedelta(days=1):
        d = last
        while d in days:
            current += 1
            d -= timedelta(days=1)
    return current, best


def _state(db: Session, user: User) -> dict:
    now = today()
    days = set(db.scalars(select(DailyAnswer.day).where(DailyAnswer.user_id == user.id)))
    cur, best = streaks(days, now)
    return {"streak": cur, "best_streak": best, "last7": [(now - timedelta(days=6 - i)) in days for i in range(7)], "total_days": len(days)}


@router.get("")
def get_today(user: User = Depends(feature_required("daily")), db: Session = Depends(get_db)):
    now = today()
    q = question_of(db, now)
    if not q:
        raise HTTPException(404, "The case of the day needs more approved questions")
    mine = db.scalar(select(DailyAnswer).where(DailyAnswer.user_id == user.id, DailyAnswer.day == now))
    out = {"day": now.isoformat(), "question": question_out(q), **_state(db, user), "answered": mine is not None, "result": None}
    if mine:
        out["result"] = {"your_key": mine.selected_key, "correct": mine.is_correct, "correct_key": q.correct_key, "explanation": q.explanation, "references": q.references}
    return out


class AnswerIn(BaseModel):
    selected_key: str = Field(pattern="^[A-E]$")


def record(db: Session, user: User, key: str) -> dict:
    """Record today's answer of `user` (the web app and the Telegram bot both use this). Raises 422 for an unknown option, 409 when already answered."""
    now = today()
    q = question_of(db, now)
    if not q or not any(o["key"] == key for o in q.options):
        raise HTTPException(422, "Unknown option")
    if db.scalar(select(DailyAnswer.id).where(DailyAnswer.user_id == user.id, DailyAnswer.day == now)):
        raise HTTPException(409, "You have already answered today's case")
    ok = key == q.correct_key
    db.add(DailyAnswer(user_id=user.id, day=now, question_id=q.id, selected_key=key, is_correct=ok))
    db.add(QuestionAttempt(user_id=user.id, question_id=q.id, selected_key=key, is_correct=ok, mode="daily"))
    prog.record_question(db, user.id, q, ok)
    try:
        db.commit()
    except IntegrityError:  # two requests at once
        db.rollback()
        raise HTTPException(409, "You have already answered today's case") from None
    return {"correct": ok, "correct_key": q.correct_key, "explanation": q.explanation, "references": q.references, **_state(db, user)}


@router.post("/answer")
def answer(body: AnswerIn, user: User = Depends(feature_required("daily")), db: Session = Depends(get_db)):
    return record(db, user, body.selected_key)
