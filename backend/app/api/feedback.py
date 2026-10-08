from __future__ import annotations

import html
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from app.api.localize import LocalizedRoute
from app.core.config import settings
from app.core.deps import get_current_user
from app.core.ratelimit import limiter
from app.db.models import RoadmapItem, User, UserFeedback
from app.db.session import get_db
from app.services import mailer

logger = logging.getLogger("anatova.feedback")

KINDS = "complaint|bug|suggestion|praise|other"
PER_DAY = 10  # messages per learner per day: enough to say everything, not enough to flood the administrator's inbox

router = APIRouter(tags=["feedback"])
roadmap_router = APIRouter(tags=["roadmap"], route_class=LocalizedRoute)  # the roadmap is ours and is translated; what a learner writes never is


class FeedbackIn(BaseModel):
    kind: str = Field(default="suggestion", pattern=f"^({KINDS})$")
    message: str = Field(min_length=5, max_length=2000)
    page: str = Field(default="", max_length=120)


def feedback_out(f: UserFeedback) -> dict:
    return {"id": f.id, "kind": f.kind, "message": f.message, "page": f.page, "status": f.status, "admin_reply": f.admin_reply, "created_at": f.created_at, "replied_at": f.replied_at}


def _notify_owner(kind: str, email: str, message: str, page: str) -> None:
    if settings.SUPPORT_EMAIL and mailer.configured():
        body = f"Kind: {kind}\nFrom: {email}\nPage: {page or '-'}\n\n{message}\n\nAnswer it in the admin console (Feedback)."
        escaped = html.escape(body)
        mailer.send(settings.SUPPORT_EMAIL, f"[ANATOVA] New {kind} from a learner", body, f"<pre>{escaped}</pre>")


@router.post("/feedback", status_code=201)
def send_feedback(body: FeedbackIn, background: BackgroundTasks, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not limiter.allow(f"feedback:{user.id}", PER_DAY, 86400)[0]:
        raise HTTPException(429, "You have sent many messages today. Please try again tomorrow.", headers={"Retry-After": "3600"})
    f = UserFeedback(user_id=user.id, kind=body.kind, message=body.message.strip(), page=body.page.strip())
    db.add(f)
    db.commit()
    background.add_task(_notify_owner, f.kind, user.email, f.message, f.page)
    return feedback_out(f)


@router.get("/feedback/mine")
def my_feedback(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(UserFeedback).where(UserFeedback.user_id == user.id).order_by(UserFeedback.created_at.desc()).limit(100)).all()
    return {"items": [feedback_out(f) for f in rows]}


@roadmap_router.get("/roadmap")
def roadmap(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    order = case((RoadmapItem.status == "in_progress", 0), (RoadmapItem.status == "planned", 1), else_=2)
    rows = db.scalars(select(RoadmapItem).order_by(order, RoadmapItem.sort_order, RoadmapItem.created_at.desc())).all()
    return {"items": [{"id": r.id, "title": r.title, "description": r.description, "status": r.status, "kind": r.kind, "done_at": r.done_at} for r in rows]}
