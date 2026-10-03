from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.localize import LocalizedRoute
from app.core.deps import feature_required
from app.core.security import utcnow
from app.db.models import Exam, Goal, Profile, StudyPlan, StudyPlanTask, StudySession, User
from app.db.session import get_db
from app.services import progress as prog
from app.services import studyplan as svc

router = APIRouter(tags=["study"], route_class=LocalizedRoute)
dep = feature_required("study_plan")


class PlanIn(BaseModel):
    exam_name: str = Field(min_length=2, max_length=120)
    exam_code: str | None = None
    exam_date: date
    subjects: list[str] = Field(min_length=1, max_length=20)
    weak_areas: list[str] = Field(default_factory=list, max_length=20)
    hours_per_weekday: float = Field(default=2.0, ge=0, le=14)
    hours_per_weekend_day: float = Field(default=3.0, ge=0, le=16)


class AdjustIn(BaseModel):
    hours_per_weekday: float | None = Field(default=None, ge=0, le=14)
    hours_per_weekend_day: float | None = Field(default=None, ge=0, le=16)
    exam_date: date | None = None
    weak_areas: list[str] | None = Field(default=None, max_length=20)
    subjects: list[str] | None = Field(default=None, min_length=1, max_length=20)


class TaskPatch(BaseModel):
    done: bool


def _plan(db: Session, user: User, pid: str) -> StudyPlan:
    p = db.get(StudyPlan, pid)
    if not p or p.user_id != user.id:
        raise HTTPException(404, "Plan not found")
    return p


@router.post("/study-plan", status_code=201)
def create(body: PlanIn, user: User = Depends(dep), db: Session = Depends(get_db)):
    exam_id = None
    if body.exam_code:
        exam = db.scalar(select(Exam).where(Exam.code == body.exam_code))
        exam_id = exam.id if exam else None
    try:
        plan = svc.create_plan(db, user.id, exam_name=body.exam_name, exam_date=body.exam_date, subjects=body.subjects, weak=body.weak_areas, hours_weekday=body.hours_per_weekday, hours_weekend=body.hours_per_weekend_day, exam_id=exam_id)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    profile = db.get(Profile, user.id)
    if profile:
        profile.target_exam, profile.exam_date = body.exam_name, body.exam_date
        db.commit()
    return svc.plan_out(db, plan)


@router.get("/study-plan")
def current(user: User = Depends(dep), db: Session = Depends(get_db)):
    plan = db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id, StudyPlan.status == "active").order_by(StudyPlan.created_at.desc()))
    return {"plan": svc.plan_out(db, plan) if plan else None}


@router.post("/study-plan/{pid}/adjust")
def adjust(pid: str, body: AdjustIn, user: User = Depends(dep), db: Session = Depends(get_db)):
    plan = _plan(db, user, pid)
    try:
        svc.adjust_plan(db, plan, hours_weekday=body.hours_per_weekday, hours_weekend=body.hours_per_weekend_day, exam_date=body.exam_date, weak=body.weak_areas, subjects=body.subjects)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return svc.plan_out(db, plan)


@router.delete("/study-plan/{pid}", status_code=204)
def delete(pid: str, user: User = Depends(dep), db: Session = Depends(get_db)):
    plan = _plan(db, user, pid)
    for t in db.scalars(select(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id)):
        db.delete(t)
    db.delete(plan)
    db.commit()


@router.patch("/study-plan/tasks/{tid}")
def patch_task(tid: str, body: TaskPatch, user: User = Depends(dep), db: Session = Depends(get_db)):
    t = db.get(StudyPlanTask, tid)
    if not t or t.user_id != user.id:
        raise HTTPException(404, "Task not found")
    was_done = t.done
    t.done, t.done_at = body.done, (utcnow() if body.done else None)
    if body.done and not was_done and t.kind in ("study", "revision", "mock") and t.minutes:
        db.add(StudySession(user_id=user.id, activity=t.kind, plan_task_id=t.id, started_at=utcnow(), duration_s=t.minutes * 60, note=t.title[:150]))
        prog.record(db, user.id, None, None, minutes=t.minutes)
    db.commit()
    return {"id": t.id, "done": t.done}


# ------------------------------------------------------------------ study sessions & goals (progress inputs)


class SessionIn(BaseModel):
    activity: str = Field(default="study", pattern="^(study|questions|flashcards|reading|case|osce|other)$")
    minutes: int = Field(ge=1, le=600)
    subject_id: str | None = None
    note: str = Field(default="", max_length=200)


class GoalIn(BaseModel):
    kind: str = Field(pattern="^(questions|minutes|cards|cases|osce)$")
    period: str = Field(default="daily", pattern="^(daily|weekly)$")
    target: int = Field(ge=1, le=100000)


@router.post("/study-sessions", status_code=201)
def log_session(body: SessionIn, user: User = Depends(dep), db: Session = Depends(get_db)):
    s = StudySession(user_id=user.id, activity=body.activity, subject_id=body.subject_id, started_at=utcnow(), duration_s=body.minutes * 60, note=body.note)
    db.add(s)
    prog.record(db, user.id, body.subject_id, None, minutes=body.minutes)
    db.commit()
    return {"id": s.id}


@router.get("/goals")
def list_goals(user: User = Depends(dep), db: Session = Depends(get_db)):
    return {"items": [{"id": g.id, "kind": g.kind, "period": g.period, "target": g.target} for g in db.scalars(select(Goal).where(Goal.user_id == user.id, Goal.active.is_(True)))]}


@router.post("/goals", status_code=201)
def add_goal(body: GoalIn, user: User = Depends(dep), db: Session = Depends(get_db)):
    existing = db.scalar(select(Goal).where(Goal.user_id == user.id, Goal.kind == body.kind, Goal.period == body.period, Goal.active.is_(True)))
    if existing:
        existing.target = body.target
        db.commit()
        return {"id": existing.id}
    g = Goal(user_id=user.id, kind=body.kind, period=body.period, target=body.target)
    db.add(g)
    db.commit()
    return {"id": g.id}


@router.delete("/goals/{gid}", status_code=204)
def delete_goal(gid: str, user: User = Depends(dep), db: Session = Depends(get_db)):
    g = db.get(Goal, gid)
    if not g or g.user_id != user.id:
        raise HTTPException(404, "Goal not found")
    g.active = False
    db.commit()
