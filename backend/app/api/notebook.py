"""The mistake notebook: the questions a learner got wrong and has not yet got right twice in a row, grouped by where the weakness is, and a practice
session made of them (topped up with unseen questions from the same weak topics).

Only attempts whose answers the learner has already been shown count: a timed or exam block that is still running keeps its answers hidden here too.
"""

from __future__ import annotations

import random
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.localize import LocalizedRoute
from app.api.mcq import question_out, visible_filter
from app.core.deps import feature_required
from app.core.security import utcnow
from app.db.models import Flashcard, PracticeSession, Question, QuestionAttempt, Subject, Topic, User
from app.db.session import get_db

router = APIRouter(prefix="/notebook", tags=["notebook"], route_class=LocalizedRoute)

MASTERED_AFTER = 2  # consecutive right answers that take a question out of the notebook


def _history(db: Session, user: User) -> dict[str, list[QuestionAttempt]]:
    hidden = set(db.scalars(select(PracticeSession.id).where(PracticeSession.user_id == user.id, PracticeSession.finished_at.is_(None), PracticeSession.mode.in_(("exam", "timed")))))
    by_q: dict[str, list[QuestionAttempt]] = defaultdict(list)
    for a in db.scalars(select(QuestionAttempt).where(QuestionAttempt.user_id == user.id).order_by(QuestionAttempt.created_at)):
        if a.session_id in hidden:
            continue
        by_q[a.question_id].append(a)
    return by_q


def _is_open(attempts: list[QuestionAttempt]) -> bool:
    """Wrong at least once, and not right on its last MASTERED_AFTER attempts."""
    if all(a.is_correct for a in attempts):
        return False
    return not (len(attempts) >= MASTERED_AFTER and all(a.is_correct for a in attempts[-MASTERED_AFTER:]))


@router.get("")
def notebook(subject_id: str | None = None, limit: int = Query(100, ge=1, le=300), user: User = Depends(feature_required("notebook")), db: Session = Depends(get_db)):
    hist = _history(db, user)
    open_ids = [qid for qid, att in hist.items() if _is_open(att)]
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(list(hist) or [""]), visible_filter(user)))}
    items = []
    for qid in open_ids:
        q = qs.get(qid)
        if not q or (subject_id and q.subject_id != subject_id):
            continue
        att = hist[qid]
        wrong = [a for a in att if not a.is_correct]
        items.append({
            "id": q.id, "stem": q.stem, "options": q.options, "correct_key": q.correct_key, "explanation": q.explanation, "subject_id": q.subject_id, "topic_id": q.topic_id,
            "my_key": wrong[-1].selected_key, "wrong_count": len(wrong), "attempts": len(att), "last_wrong_at": wrong[-1].created_at,
        })
    items.sort(key=lambda i: (i["last_wrong_at"], i["wrong_count"]), reverse=True)
    # where the weakness is: per topic, open questions and the accuracy over all attempts
    names = {t.id: t.name for t in db.scalars(select(Topic))}
    snames = {s.id: s.name for s in db.scalars(select(Subject))}
    agg: dict[tuple[str, str], dict] = {}
    for qid, att in hist.items():
        q = qs.get(qid)
        if not q:
            continue
        a = agg.setdefault((q.subject_id or "", q.topic_id or ""), {"subject_id": q.subject_id, "topic_id": q.topic_id, "subject": snames.get(q.subject_id or "", ""), "topic": names.get(q.topic_id or "", ""), "open": 0, "attempts": 0, "correct": 0})
        a["attempts"] += len(att)
        a["correct"] += sum(1 for x in att if x.is_correct)
        a["open"] += 1 if qid in open_ids else 0
    weak = sorted((dict(a, accuracy=round(a["correct"] / a["attempts"], 3)) for a in agg.values() if a["open"]), key=lambda a: (-a["open"], a["accuracy"]))
    mastered = sum(1 for qid, att in hist.items() if qid in qs and not _is_open(att) and any(not a.is_correct for a in att))
    return {"summary": {"open": len(items), "mastered": mastered, "answered": len(hist)}, "weak_topics": weak[:12], "items": items[:limit]}


class PracticeIn(BaseModel):
    subject_id: str | None = None
    topic_id: str | None = None
    count: int = Field(default=10, ge=1, le=30)
    top_up: bool = True  # fill the session with unseen questions of the same weak topics when there are fewer mistakes than `count`


@router.post("/practice", status_code=201)
def practice(body: PracticeIn, user: User = Depends(feature_required("notebook")), db: Session = Depends(get_db)):
    hist = _history(db, user)
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(list(hist) or [""]), visible_filter(user)))}

    def wanted(q: Question) -> bool:
        return (not body.subject_id or q.subject_id == body.subject_id) and (not body.topic_id or q.topic_id == body.topic_id)

    ids = [qid for qid, att in hist.items() if qid in qs and _is_open(att) and wanted(qs[qid])]
    random.shuffle(ids)
    ids = ids[: body.count]
    if body.top_up and len(ids) < body.count:
        topics = {(qs[i].subject_id, qs[i].topic_id) for i in ids}
        pool = [q for q in db.scalars(select(Question).where(visible_filter(user), Question.language == "en")) if q.id not in hist and (q.subject_id, q.topic_id) in topics]
        random.shuffle(pool)
        ids += [q.id for q in pool[: body.count - len(ids)]]
    if not ids:
        raise HTTPException(404, "Nothing to practise: no open mistakes for these filters")
    sess = PracticeSession(user_id=user.id, mode="review", question_ids=ids, config={"source": "notebook", **body.model_dump()})
    db.add(sess)
    db.commit()
    rows = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(ids)))}
    return {"id": sess.id, "mode": sess.mode, "time_limit_s": None, "started_at": sess.started_at, "questions": [question_out(rows[i]) for i in ids if i in rows]}


class CardsIn(BaseModel):
    subject_id: str | None = None
    topic_id: str | None = None
    count: int = Field(default=30, ge=1, le=60)


@router.post("/cards", status_code=201)
def make_cards(body: CardsIn, user: User = Depends(feature_required("notebook")), db: Session = Depends(get_db)):
    """One flashcard for each open mistake (the question on the front, the right answer and the explanation on the back), for the spaced repetition of the
    flashcards page. A question that already has a card from the notebook is not made again."""
    hist = _history(db, user)
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(list(hist) or [""]), visible_filter(user)))}
    have = {c.front for c in db.scalars(select(Flashcard).where(Flashcard.user_id == user.id))}
    made = skipped = 0
    for qid, att in hist.items():
        q = qs.get(qid)
        if not q or not _is_open(att) or (body.subject_id and q.subject_id != body.subject_id) or (body.topic_id and q.topic_id != body.topic_id):
            continue
        if made >= body.count:
            break
        nl = chr(10)
        front = q.stem.strip() + nl + nl + nl.join(f"{o['key']}. {o['text']}" for o in q.options)
        if front in have:
            skipped += 1
            continue
        right = next((o["text"] for o in q.options if o["key"] == q.correct_key), "")
        back = f"{q.correct_key}. {right}" + (nl + nl + q.explanation.strip() if q.explanation.strip() else "")
        db.add(Flashcard(user_id=user.id, front=front, back=back, subject_id=q.subject_id, topic_id=q.topic_id, tags=["notebook"], origin="notebook", due_at=utcnow()))
        have.add(front)
        made += 1
    db.commit()
    return {"created": made, "already_had": skipped}
