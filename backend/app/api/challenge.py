"""The weekly challenge: the same ten questions for everyone in an ISO week, one attempt each, ranked by score and then by time.

The questions are fixed when the first learner of the week opens the challenge (`challenge_weeks`), the server measures the time, correct answers are not
sent before the attempt is submitted, and the leaderboard shows only the nickname the learner chose (never the name or the e-mail address).
"""

from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.api.localize import LocalizedRoute
from app.api.mcq import question_out
from app.core.deps import feature_required
from app.core.security import utcnow
from app.db.models import ChallengeEntry, ChallengeWeek, Profile, Question, QuestionAttempt, User
from app.db.session import get_db
from app.services import progress as prog

router = APIRouter(prefix="/challenge", tags=["challenge"], route_class=LocalizedRoute)

QUESTIONS_PER_WEEK = 10
MIN_QUESTIONS = 5  # fewer approved questions than this and there is no challenge yet
MAX_TIME_S = 1800  # the clock stops counting after half an hour
_NICK = re.compile(r"^[\w .\-]{2,24}$", re.UNICODE)


def week_key(now: datetime | None = None) -> str:
    iso = (now or utcnow()).isocalendar()
    return f"{iso.year}-W{iso.week:02d}"


def week_end(now: datetime | None = None) -> datetime:
    now = (now or utcnow()).astimezone(timezone.utc)
    monday = (now - timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return monday + timedelta(days=7)


def clean_nickname(raw: str | None) -> str:
    nick = " ".join((raw or "").split())
    if not nick:
        return ""
    if not _NICK.match(nick) or "@" in nick or "http" in nick.lower() or "www." in nick.lower():
        raise HTTPException(422, "Nickname: 2-24 letters, digits, spaces, dots, dashes or underscores (no addresses or links).")
    return nick


def ensure_week(db: Session, key: str) -> ChallengeWeek:
    row = db.get(ChallengeWeek, key)
    if row:
        return row
    ids = sorted(db.scalars(select(Question.id).where(Question.status == "approved", Question.language == "en")))
    if len(ids) < MIN_QUESTIONS:
        raise HTTPException(404, "The weekly challenge needs more approved questions")
    row = ChallengeWeek(week_key=key, question_ids=random.Random(key).sample(ids, min(QUESTIONS_PER_WEEK, len(ids))))
    db.add(row)
    try:
        db.commit()
    except IntegrityError:  # another learner created the week at the same moment
        db.rollback()
        row = db.get(ChallengeWeek, key)
    return row


def _entry(db: Session, user: User, key: str) -> ChallengeEntry | None:
    return db.scalar(select(ChallengeEntry).where(ChallengeEntry.week_key == key, ChallengeEntry.user_id == user.id))


def _summary(e: ChallengeEntry | None) -> dict | None:
    return None if not e else {"nickname": e.nickname, "correct": e.correct, "total": e.total, "time_s": e.time_s, "finished": e.finished_at is not None}


def _rank(db: Session, key: str, e: ChallengeEntry) -> int:
    ahead = db.scalar(select(func.count()).select_from(ChallengeEntry).where(
        ChallengeEntry.week_key == key, ChallengeEntry.finished_at.is_not(None),
        (ChallengeEntry.correct > e.correct) | ((ChallengeEntry.correct == e.correct) & (ChallengeEntry.time_s < e.time_s))))
    return int(ahead or 0) + 1


@router.get("/current")
def current(user: User = Depends(feature_required("challenge")), db: Session = Depends(get_db)):
    key = week_key()
    e = _entry(db, user, key)
    played = int(db.scalar(select(func.count()).select_from(ChallengeEntry).where(ChallengeEntry.week_key == key, ChallengeEntry.finished_at.is_not(None))) or 0)
    wk = db.get(ChallengeWeek, key)
    profile = db.get(Profile, user.id)
    return {
        "week": key, "closes_at": week_end(), "total": len(wk.question_ids) if wk else QUESTIONS_PER_WEEK, "state": "done" if e and e.finished_at else "in_progress" if e else "not_started",
        "my": _summary(e), "rank": _rank(db, key, e) if e and e.finished_at else None, "participants": played, "nickname": (profile.preferences or {}).get("challenge_nickname", "") if profile else "",
    }


class StartIn(BaseModel):
    nickname: str | None = Field(default=None, max_length=40)


@router.post("/start")
def start(body: StartIn, user: User = Depends(feature_required("challenge")), db: Session = Depends(get_db)):
    key = week_key()
    wk = ensure_week(db, key)
    e = _entry(db, user, key)
    if e and e.finished_at:
        raise HTTPException(409, "You have already played this week's challenge")
    if not e:
        profile = db.get(Profile, user.id)
        nick = clean_nickname(body.nickname) or ((profile.preferences or {}).get("challenge_nickname", "") if profile else "")
        e = ChallengeEntry(week_key=key, user_id=user.id, nickname=nick, total=len(wk.question_ids), answers={})
        db.add(e)
        if profile and nick:
            profile.preferences = {**(profile.preferences or {}), "challenge_nickname": nick}
            flag_modified(profile, "preferences")
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            e = _entry(db, user, key)
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(wk.question_ids)))}
    return {"week": key, "started_at": e.started_at, "closes_at": week_end(), "questions": [question_out(qs[i]) for i in wk.question_ids if i in qs]}


class SubmitIn(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict, max_length=30)


@router.post("/submit")
def submit(body: SubmitIn, user: User = Depends(feature_required("challenge")), db: Session = Depends(get_db)):
    key = week_key()
    wk = db.get(ChallengeWeek, key)
    e = _entry(db, user, key)
    if not wk or not e:
        raise HTTPException(409, "Start the challenge first")
    if e.finished_at:
        raise HTTPException(409, "You have already played this week's challenge")
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(wk.question_ids)))}
    review, correct = [], 0
    for qid in wk.question_ids:
        q = qs.get(qid)
        if not q:
            continue
        chosen = body.answers.get(qid, "")
        ok = chosen == q.correct_key
        correct += ok
        if chosen and any(o["key"] == chosen for o in q.options):
            db.add(QuestionAttempt(user_id=user.id, question_id=qid, selected_key=chosen, is_correct=ok, mode="challenge"))
            prog.record_question(db, user.id, q, ok)
        review.append({"id": qid, "stem": q.stem, "options": q.options, "your_key": chosen, "correct_key": q.correct_key, "explanation": q.explanation, "references": q.references, "correct": ok})
    now = utcnow()
    e.finished_at, e.correct, e.total = now, correct, len(review)
    e.time_s = int(min(MAX_TIME_S, max(1, (now - e.started_at).total_seconds())))
    e.answers = {k: v for k, v in body.answers.items() if k in qs}
    db.commit()
    return {"week": key, "correct": correct, "total": len(review), "time_s": e.time_s, "rank": _rank(db, key, e), "review": review}


@router.get("/leaderboard")
def leaderboard(week: str | None = Query(default=None, pattern=r"^\d{4}-W\d{2}$"), user: User = Depends(feature_required("challenge")), db: Session = Depends(get_db)):
    key = week or week_key()
    rows = list(db.scalars(select(ChallengeEntry).where(ChallengeEntry.week_key == key, ChallengeEntry.finished_at.is_not(None))
                           .order_by(ChallengeEntry.correct.desc(), ChallengeEntry.time_s.asc(), ChallengeEntry.finished_at.asc()).limit(20)))
    mine = _entry(db, user, key)
    return {
        "week": key,
        "top": [{"rank": i + 1, "nickname": r.nickname, "correct": r.correct, "total": r.total, "time_s": r.time_s, "me": r.user_id == user.id} for i, r in enumerate(rows)],
        "me": ({**_summary(mine), "rank": _rank(db, key, mine)} if mine and mine.finished_at else None),
    }
