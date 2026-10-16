"""Question reports: a learner says a question is wrong, unclear, out of date or misspelt; physician editors and administrators work through the queue.

A learner may have one open report per question and 20 a day; the reporter is kept for the editors (to ask) but never shown to other learners. A report does not change the question: an editor
decides (accepted, rejected, fixed) and writes a note, and an administrator corrects the question in the content console.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.deps import audit, get_current_user, require_editor
from app.core.security import utcnow
from app.db.models import Question, QuestionReport, Topic, User
from app.db.session import get_db

router = APIRouter(tags=["reports"])
editor_router = APIRouter(prefix="/admin/question-reports", tags=["admin"], dependencies=[Depends(require_editor)])

KINDS = "^(wrong_answer|unclear|outdated|typo|other)$"
MAX_PER_DAY = 20


class ReportIn(BaseModel):
    kind: str = Field(pattern=KINDS)
    message: str = Field(default="", max_length=500)


@router.post("/questions/{qid}/report", status_code=201)
def report_question(qid: str, body: ReportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if not q or q.status == "rejected" or (q.status != "approved" and q.created_by != user.id and user.role == "student"):
        raise HTTPException(404, "Question not found")
    if db.scalar(select(QuestionReport.id).where(QuestionReport.question_id == qid, QuestionReport.user_id == user.id, QuestionReport.status == "open")):
        raise HTTPException(409, "You have already reported this question; an editor will look at it")
    today = db.scalar(select(func.count()).select_from(QuestionReport).where(QuestionReport.user_id == user.id, QuestionReport.created_at >= utcnow() - timedelta(days=1))) or 0
    if today >= MAX_PER_DAY:
        raise HTTPException(429, "Too many reports today")
    r = QuestionReport(question_id=qid, user_id=user.id, kind=body.kind, message=" ".join(body.message.split()))
    db.add(r)
    db.commit()
    return {"id": r.id, "status": r.status}


@editor_router.get("")
def queue(status: str = Query("open", pattern="^(open|accepted|rejected|fixed|all)$"), limit: int = Query(50, le=200), db: Session = Depends(get_db)):
    stmt = select(QuestionReport).order_by(QuestionReport.created_at.desc()).limit(limit)
    if status != "all":
        stmt = stmt.where(QuestionReport.status == status)
    rows = list(db.scalars(stmt))
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_([r.question_id for r in rows] or [""])))}
    topics = {t.id: t.name for t in db.scalars(select(Topic))}
    open_counts = dict(db.execute(select(QuestionReport.question_id, func.count()).where(QuestionReport.status == "open").group_by(QuestionReport.question_id)).all())
    items = []
    for r in rows:
        q = qs.get(r.question_id)
        items.append({
            "id": r.id, "kind": r.kind, "message": r.message, "status": r.status, "created_at": r.created_at, "reviewer_note": r.reviewer_note, "resolved_at": r.resolved_at,
            "open_for_question": int(open_counts.get(r.question_id, 0)),
            "question": ({"id": q.id, "stem": q.stem, "options": q.options, "correct_key": q.correct_key, "explanation": q.explanation, "topic": topics.get(q.topic_id or "", ""), "origin": q.origin, "status": q.status} if q else None),
        })
    total_open = db.scalar(select(func.count()).select_from(QuestionReport).where(QuestionReport.status == "open")) or 0
    return {"items": items, "open": int(total_open)}


class ResolveIn(BaseModel):
    status: str = Field(pattern="^(accepted|rejected|fixed)$")
    note: str = Field(default="", max_length=500)


@editor_router.patch("/{rid}")
def resolve(rid: str, body: ResolveIn, request: Request, editor: User = Depends(require_editor), db: Session = Depends(get_db)):
    r = db.get(QuestionReport, rid)
    if not r:
        raise HTTPException(404, "Report not found")
    r.status, r.reviewer_note, r.reviewer_id, r.resolved_at = body.status, body.note.strip(), editor.id, utcnow()
    db.commit()
    audit(db, request, editor.id, "editor.question_report_resolved", "question_report", rid, status=body.status, question=r.question_id)
    return {"id": r.id, "status": r.status}
