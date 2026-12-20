from __future__ import annotations

import os
import re
import uuid
from datetime import date, timedelta
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.ai import cache
from app.ai import router as llm
from app.ai.providers import ChatMessage
from app.core.config import settings
from app.core.deps import audit, require_admin
from app.core.security import utcnow
from app.db.models import (
    AuditLog, CaseAttempt, ClinicalCase, Citation, Conversation, Document, Drug, Entitlement, Exam, Feedback, ManualSubscriptionRequest, Message,
    MedicalSource, OSCEAttempt, OSCEStation, Profile, RoadmapItem, UserFeedback, Question, QuestionAttempt, QuestionExam, RefreshToken, SearchHistory, Subject, Subscription, Topic, User,
)
from app.db.session import get_db
from app.rag import ingest as rag_ingest
from app.rag import textproc
from app.rag.retrieval import assemble_context, hybrid_search
from app.research.repo import find_existing, normalize_doi, source_dict
from app.research.source_ranking import EVIDENCE_RANK, classify_domain, domain_of, tier_score
from app.services import account as account_service
from app.services import cases as case_svc
from app.services import entitlements as ent
from app.services import manual_billing
from app.services import osce as osce_svc
from app.services import question_import
from app.services import questions as q_svc

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


def _page(db: Session, stmt, limit: int, offset: int):
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    return total, db.scalars(stmt.limit(limit).offset(offset)).all()


# =========================================================================================== users


class UserPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str | None = Field(default=None, pattern="^(student|editor|admin)$")
    is_active: bool | None = None


class PlanIn(BaseModel):
    plan: str = Field(pattern="^(FREE|PRO|PREMIUM)$")
    days: int | None = Field(default=None, ge=1, le=3650)


class EntitlementIn(BaseModel):
    feature: str
    granted: bool = True
    days: int | None = Field(default=None, ge=1, le=3650)


@router.get("/users")
def list_users(q: str | None = None, role: str | None = None, plan: str | None = None, limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(User)
    if q:
        stmt = stmt.where(User.email.ilike(f"%{q.strip()}%"))
    if role:
        stmt = stmt.where(User.role == role)
    if plan:
        stmt = stmt.where(User.id.in_(select(Subscription.user_id).where(Subscription.plan == plan)))
    total, rows = _page(db, stmt.order_by(User.created_at.desc()), limit, offset)
    items = []
    for u in rows:
        p = db.get(Profile, u.id)
        plan_now = ent.user_plan(db, u) if u.role != "admin" else "ADMIN"
        sub = db.scalar(select(Subscription).where(Subscription.user_id == u.id)) if plan_now not in ("FREE", "ADMIN") else None
        items.append({"id": u.id, "email": u.email, "role": u.role, "is_active": u.is_active, "created_at": u.created_at, "last_login_at": u.last_login_at, "plan": plan_now,
                      "plan_expires_at": sub.expires_at if sub else None, "name": p.full_name if p else ""})
    return {"total": total, "items": items}


@router.get("/users/{uid}")
def get_user(uid: str, db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    p = db.get(Profile, uid)
    sub = db.scalar(select(Subscription).where(Subscription.user_id == uid))
    ents = db.scalars(select(Entitlement).where(Entitlement.user_id == uid)).all()
    return {
        "id": u.id, "email": u.email, "role": u.role, "is_active": u.is_active, "created_at": u.created_at, "last_login_at": u.last_login_at,
        "profile": {"full_name": p.full_name, "level": p.level, "language": p.language, "specialty": p.specialty} if p else None,
        "subscription": {"plan": sub.plan, "status": sub.status, "source": sub.source, "expires_at": sub.expires_at} if sub else None,
        "entitlements": [{"feature": e.feature, "granted": e.granted, "expires_at": e.expires_at} for e in ents],
        "usage": {"conversations": db.scalar(select(func.count()).select_from(Conversation).where(Conversation.user_id == uid)) or 0, "attempts": db.scalar(select(func.count()).select_from(QuestionAttempt).where(QuestionAttempt.user_id == uid)) or 0},
    }


@router.patch("/users/{uid}")
def patch_user(uid: str, body: UserPatch, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == admin.id and (body.role not in (None, "admin") or body.is_active is False):
        raise HTTPException(400, "You cannot demote or deactivate your own account")
    changes = body.model_dump(exclude_unset=True)
    role_changed = "role" in changes and changes["role"] != u.role
    for k, v in changes.items():
        setattr(u, k, v)
    if body.is_active is False or role_changed:
        u.token_version = (u.token_version or 0) + 1  # role changes and deactivation take effect immediately, not when the token expires
        db.execute(RefreshToken.__table__.update().where(RefreshToken.user_id == uid, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow()))
    db.commit()
    audit(db, request, admin.id, "admin.user_update", "user", uid, **changes)
    return {"id": u.id, "role": u.role, "is_active": u.is_active}


@router.put("/users/{uid}/subscription")
def set_plan(uid: str, body: PlanIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    sub = db.scalar(select(Subscription).where(Subscription.user_id == uid)) or Subscription(user_id=uid)
    old = sub.plan
    sub.plan, sub.status, sub.source, sub.started_at = body.plan, "active", "admin", utcnow()
    sub.expires_at = utcnow() + timedelta(days=body.days) if body.days else None
    db.add(sub)
    db.commit()
    audit(db, request, admin.id, "admin.plan_set", "subscription", sub.id, user=uid, old=old, new=body.plan)
    return ent.entitlement_summary(db, u)


@router.post("/users/{uid}/entitlements")
def grant_entitlement(uid: str, body: EntitlementIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    if body.feature not in ent.FEATURE_MIN_PLAN:
        raise HTTPException(422, f"Unknown feature. Valid: {', '.join(sorted(ent.FEATURE_MIN_PLAN))}")
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    e = db.scalar(select(Entitlement).where(Entitlement.user_id == uid, Entitlement.feature == body.feature)) or Entitlement(user_id=uid, feature=body.feature)
    e.granted, e.granted_by = body.granted, admin.id
    e.expires_at = utcnow() + timedelta(days=body.days) if body.days else None
    db.add(e)
    db.commit()
    audit(db, request, admin.id, "admin.entitlement_set", "entitlement", e.id, user=uid, feature=body.feature, granted=body.granted)
    return ent.entitlement_summary(db, u)


@router.delete("/users/{uid}/entitlements/{feature}", status_code=204)
def remove_entitlement(uid: str, feature: str, db: Session = Depends(get_db)):
    db.execute(delete(Entitlement).where(Entitlement.user_id == uid, Entitlement.feature == feature))
    db.commit()


# =========================================================================================== feedback and roadmap


class FeedbackPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = Field(default=None, pattern="^(new|in_progress|fixed|declined)$")
    admin_reply: str | None = Field(default=None, max_length=2000)


class RoadmapIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(default="", max_length=1000)
    status: str = Field(default="planned", pattern="^(planned|in_progress|done)$")
    kind: str = Field(default="improvement", pattern="^(improvement|fix|feature)$")


class RoadmapPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=3, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    status: str | None = Field(default=None, pattern="^(planned|in_progress|done)$")
    kind: str | None = Field(default=None, pattern="^(improvement|fix|feature)$")


@router.get("/feedback")
def list_feedback(status: str | None = None, kind: str | None = None, limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(UserFeedback, User.email).join(User, User.id == UserFeedback.user_id)
    if status:
        stmt = stmt.where(UserFeedback.status == status)
    if kind:
        stmt = stmt.where(UserFeedback.kind == kind)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.execute(stmt.order_by(UserFeedback.created_at.desc()).limit(limit).offset(offset)).all()
    counts = dict(db.execute(select(UserFeedback.status, func.count()).group_by(UserFeedback.status)).all())
    return {"total": total, "counts": counts, "items": [
        {"id": f.id, "email": email, "kind": f.kind, "message": f.message, "page": f.page, "status": f.status, "admin_reply": f.admin_reply, "created_at": f.created_at, "replied_at": f.replied_at}
        for f, email in rows
    ]}


@router.patch("/feedback/{fid}")
def update_feedback(fid: str, body: FeedbackPatch, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    f = db.get(UserFeedback, fid)
    if not f:
        raise HTTPException(404, "Message not found")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("status"):
        f.status = changes["status"]
    if changes.get("admin_reply") is not None and changes["admin_reply"].strip() != f.admin_reply:
        f.admin_reply = changes["admin_reply"].strip()
        f.replied_at = utcnow() if f.admin_reply else None
    db.commit()
    audit(db, request, admin.id, "admin.feedback_update", "feedback", fid, status=f.status, replied=bool(f.admin_reply))
    return {"id": f.id, "status": f.status, "admin_reply": f.admin_reply, "replied_at": f.replied_at}


@router.delete("/feedback/{fid}", status_code=204)
def delete_feedback(fid: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    f = db.get(UserFeedback, fid)
    if f:
        db.delete(f)
        db.commit()
        audit(db, request, admin.id, "admin.feedback_delete", "feedback", fid)


@router.get("/roadmap")
def admin_roadmap(db: Session = Depends(get_db)):
    rows = db.scalars(select(RoadmapItem).order_by(RoadmapItem.sort_order, RoadmapItem.created_at.desc())).all()
    return {"items": [{"id": r.id, "title": r.title, "description": r.description, "status": r.status, "kind": r.kind, "done_at": r.done_at} for r in rows]}


@router.post("/roadmap", status_code=201)
def add_roadmap(body: RoadmapIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    top = db.scalar(select(func.max(RoadmapItem.sort_order))) or 0
    r = RoadmapItem(title=body.title.strip(), description=body.description.strip(), status=body.status, kind=body.kind, sort_order=top + 1, done_at=utcnow() if body.status == "done" else None)
    db.add(r)
    db.commit()
    audit(db, request, admin.id, "admin.roadmap_add", "roadmap", r.id)
    return {"id": r.id}


@router.patch("/roadmap/{rid}")
def edit_roadmap(rid: str, body: RoadmapPatch, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = db.get(RoadmapItem, rid)
    if not r:
        raise HTTPException(404, "Item not found")
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(r, k, v.strip() if isinstance(v, str) else v)
    if body.status:
        r.done_at = (r.done_at or utcnow()) if r.status == "done" else None
    db.commit()
    audit(db, request, admin.id, "admin.roadmap_edit", "roadmap", rid)
    return {"id": r.id, "status": r.status}


@router.delete("/roadmap/{rid}", status_code=204)
def delete_roadmap(rid: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    r = db.get(RoadmapItem, rid)
    if r:
        db.delete(r)
        db.commit()
        audit(db, request, admin.id, "admin.roadmap_delete", "roadmap", rid)


@router.delete("/users/{uid}")
def delete_user(uid: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Permanently delete an account and everything its owner created (same erasure as a learner deleting their own account)."""
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "User not found")
    if u.id == admin.id:
        raise HTTPException(400, "You cannot delete your own account here; use Settings")
    if u.role == "admin":
        raise HTTPException(400, "Change this administrator's role before deleting the account")
    role, plan = u.role, ent.user_plan(db, u)
    account_service.delete_account(db, u)
    audit(db, request, admin.id, "admin.user_deleted", "user", "", role=role, plan=plan)  # who did it is kept; who was deleted is not
    return {"ok": True}


@router.post("/users/{uid}/revoke-sessions")
def revoke_sessions(uid: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    n = db.execute(RefreshToken.__table__.update().where(RefreshToken.user_id == uid, RefreshToken.revoked_at.is_(None)).values(revoked_at=utcnow())).rowcount
    target = db.get(User, uid)
    if target:
        target.token_version = (target.token_version or 0) + 1
    db.commit()
    audit(db, request, admin.id, "admin.sessions_revoked", "user", uid, count=n)
    return {"revoked": n}


# =========================================================================================== curriculum & exams


class SubjectIn(BaseModel):
    slug: str = Field(pattern="^[a-z0-9\\-]{2,80}$")
    name: str = Field(min_length=2, max_length=120)
    description: str = ""
    icon: str = "book"
    sort_order: int = 0
    translations: dict = Field(default_factory=dict)


class TopicIn(BaseModel):
    slug: str = Field(pattern="^[a-z0-9\\-]{2,100}$")
    name: str = Field(min_length=2, max_length=160)
    specialty: str = ""
    description: str = ""


class ExamIn(BaseModel):
    code: str = Field(pattern="^[a-z0-9_\\-]{2,40}$")
    name: str = Field(min_length=2, max_length=160)
    category: str = "licensing"
    region: str = ""
    description: str = ""
    config: dict = Field(default_factory=dict)
    active: bool = True
    min_plan: str = Field(default="PRO", pattern="^(FREE|PRO|PREMIUM)$")


@router.post("/subjects", status_code=201)
def create_subject(body: SubjectIn, db: Session = Depends(get_db)):
    if db.scalar(select(Subject).where(Subject.slug == body.slug)):
        raise HTTPException(409, "Slug already exists")
    s = Subject(**body.model_dump())
    db.add(s)
    db.commit()
    return {"id": s.id}


@router.put("/subjects/{sid}")
def update_subject(sid: str, body: SubjectIn, db: Session = Depends(get_db)):
    s = db.get(Subject, sid)
    if not s:
        raise HTTPException(404, "Subject not found")
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    db.commit()
    return {"id": s.id}


@router.delete("/subjects/{sid}", status_code=204)
def delete_subject(sid: str, db: Session = Depends(get_db)):
    s = db.get(Subject, sid)
    if s:
        db.delete(s)
        db.commit()


@router.post("/subjects/{sid}/topics", status_code=201)
def create_topic(sid: str, body: TopicIn, db: Session = Depends(get_db)):
    if not db.get(Subject, sid):
        raise HTTPException(404, "Subject not found")
    t = Topic(subject_id=sid, **body.model_dump())
    db.add(t)
    db.commit()
    return {"id": t.id}


@router.get("/subjects")
def admin_subjects(db: Session = Depends(get_db)):
    """All subjects with their topics and question counts (every status), for the curriculum editor."""
    by_subject = dict(db.execute(select(Question.subject_id, func.count()).group_by(Question.subject_id)).all())
    by_topic = dict(db.execute(select(Question.topic_id, func.count()).group_by(Question.topic_id)).all())
    out = []
    for s in db.scalars(select(Subject).order_by(Subject.sort_order, Subject.name)):
        topics = db.scalars(select(Topic).where(Topic.subject_id == s.id).order_by(Topic.name)).all()
        out.append({
            "id": s.id, "slug": s.slug, "name": s.name, "description": s.description, "icon": s.icon, "sort_order": s.sort_order,
            "translations": s.translations or {}, "question_count": by_subject.get(s.id, 0),
            "topics": [{"id": t.id, "slug": t.slug, "name": t.name, "specialty": t.specialty, "description": t.description, "question_count": by_topic.get(t.id, 0)} for t in topics],
        })
    return {"items": out}


@router.put("/topics/{tid}")
def update_topic(tid: str, body: TopicIn, db: Session = Depends(get_db)):
    t = db.get(Topic, tid)
    if not t:
        raise HTTPException(404, "Topic not found")
    for k, v in body.model_dump().items():
        setattr(t, k, v)
    db.commit()
    return {"id": t.id}


@router.delete("/topics/{tid}", status_code=204)
def delete_topic(tid: str, db: Session = Depends(get_db)):
    t = db.get(Topic, tid)
    if t:
        db.delete(t)
        db.commit()


@router.get("/exams")
def admin_exams(db: Session = Depends(get_db)):
    out = []
    for e in db.scalars(select(Exam).order_by(Exam.name)):
        n = db.scalar(select(func.count()).select_from(QuestionExam).where(QuestionExam.exam_id == e.id)) or 0
        out.append({"id": e.id, "code": e.code, "name": e.name, "category": e.category, "region": e.region, "description": e.description, "config": e.config, "active": e.active, "min_plan": e.min_plan, "question_count": n})
    return {"items": out}


@router.post("/exams", status_code=201)
def create_exam(body: ExamIn, db: Session = Depends(get_db)):
    if db.scalar(select(Exam).where(Exam.code == body.code)):
        raise HTTPException(409, "Exam code already exists")
    e = Exam(**body.model_dump())
    db.add(e)
    db.commit()
    return {"id": e.id}


@router.put("/exams/{eid}")
def update_exam(eid: str, body: ExamIn, db: Session = Depends(get_db)):
    e = db.get(Exam, eid)
    if not e:
        raise HTTPException(404, "Exam not found")
    for k, v in body.model_dump().items():
        setattr(e, k, v)
    db.commit()
    return {"id": e.id}


@router.delete("/exams/{eid}", status_code=204)
def delete_exam(eid: str, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Delete an exam definition. Its questions stay in the bank; practice sessions that used it keep their results."""
    e = db.get(Exam, eid)
    if not e:
        raise HTTPException(404, "Exam not found")
    code = e.code
    db.delete(e)
    db.commit()
    audit(db, request, admin.id, "admin.exam_deleted", "exam", eid, code=code)


@router.post("/exams/{eid}/questions")
def assign_questions(eid: str, question_ids: list[str], db: Session = Depends(get_db)):
    if not db.get(Exam, eid):
        raise HTTPException(404, "Exam not found")
    have = set(db.scalars(select(QuestionExam.question_id).where(QuestionExam.exam_id == eid)))
    added = 0
    for qid in question_ids:
        if qid not in have and db.get(Question, qid):
            db.add(QuestionExam(question_id=qid, exam_id=eid))
            added += 1
    db.commit()
    return {"added": added}


# =========================================================================================== questions


class QuestionIn(BaseModel):
    stem: str = Field(min_length=10, max_length=4000)
    options: list[dict] = Field(min_length=4, max_length=5)
    correct_key: str = Field(pattern="^[A-E]$")
    explanation: str = Field(default="", max_length=6000)
    difficulty: int = Field(default=3, ge=1, le=5)
    subject_id: str | None = None
    topic_id: str | None = None
    specialty: str = ""
    source: str = ""
    references: list[dict] = Field(default_factory=list)
    language: str = Field(default="en", pattern="^(en|ar|ru|de)$")
    exam_codes: list[str] = Field(default_factory=list)
    status: str = Field(default="approved", pattern="^(draft|pending_review|validated|approved|rejected)$")

    @field_validator("references")
    @classmethod
    def _references(cls, refs: list[dict]) -> list[dict]:
        for r in refs:
            if isinstance(r, dict) and r.get("url"):
                r["url"] = web_address(str(r["url"]))
        return refs


class StatusIn(BaseModel):
    status: str = Field(pattern="^(draft|pending_review|validated|approved|rejected)$")


def _apply_exams(db: Session, q: Question, codes: list[str]) -> None:
    db.execute(delete(QuestionExam).where(QuestionExam.question_id == q.id))
    for code in codes:
        e = db.scalar(select(Exam).where(Exam.code == code))
        if e:
            db.add(QuestionExam(question_id=q.id, exam_id=e.id))


@router.get("/questions")
def admin_questions(status: str | None = None, origin: str | None = None, q: str | None = None, limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(Question)
    if status:
        stmt = stmt.where(Question.status == status)
    if origin:
        stmt = stmt.where(Question.origin == origin)
    if q:
        stmt = stmt.where(Question.stem.ilike(f"%{q}%"))
    total, rows = _page(db, stmt.order_by(Question.created_at.desc()), limit, offset)
    return {"total": total, "items": [{"id": r.id, "stem": r.stem, "options": r.options, "correct_key": r.correct_key, "explanation": r.explanation, "difficulty": r.difficulty, "status": r.status, "origin": r.origin, "subject_id": r.subject_id, "topic_id": r.topic_id, "language": r.language, "validation": r.validation, "references": r.references} for r in rows]}


@router.post("/questions", status_code=201)
def create_question(body: QuestionIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    data = body.model_dump(exclude={"exam_codes"})
    data["options"] = [{"key": o["key"], "text": str(o["text"])} for o in data["options"]]
    issues, warns = q_svc.validate_structure(data)
    if issues:
        raise HTTPException(422, {"issues": issues, "warnings": warns})
    q = Question(**data, origin="admin", created_by=admin.id, validation={"structure_issues": [], "warnings": warns, "llm_checked": False, "by": "admin"})
    db.add(q)
    db.flush()
    _apply_exams(db, q, body.exam_codes)
    db.commit()
    return {"id": q.id, "warnings": warns}


@router.put("/questions/{qid}")
def update_question(qid: str, body: QuestionIn, db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if not q:
        raise HTTPException(404, "Question not found")
    data = body.model_dump(exclude={"exam_codes"})
    data["options"] = [{"key": o["key"], "text": str(o["text"])} for o in data["options"]]
    issues, warns = q_svc.validate_structure(data)
    if issues:
        raise HTTPException(422, {"issues": issues, "warnings": warns})
    for k, v in data.items():
        if k in body.model_fields_set:
            setattr(q, k, v)
    if "exam_codes" in body.model_fields_set:
        _apply_exams(db, q, body.exam_codes)
    db.commit()
    return {"id": q.id, "warnings": warns}


@router.post("/questions/{qid}/status")
def set_question_status(qid: str, body: StatusIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if not q:
        raise HTTPException(404, "Question not found")
    q.status = body.status
    db.commit()
    audit(db, request, admin.id, "admin.question_status", "question", qid, status=body.status)
    return {"id": q.id, "status": q.status}


@router.post("/questions/{qid}/validate")
def revalidate_question(qid: str, db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if not q:
        raise HTTPException(404, "Question not found")
    report = q_svc.validate_question({"stem": q.stem, "options": q.options, "correct_key": q.correct_key, "explanation": q.explanation, "difficulty": q.difficulty}, "")
    q.validation = report
    db.commit()
    return report


@router.delete("/questions/{qid}", status_code=204)
def delete_question(qid: str, db: Session = Depends(get_db)):
    q = db.get(Question, qid)
    if q:
        db.delete(q)
        db.commit()


XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/questions/import/template")
def question_import_template(db: Session = Depends(get_db)):
    """Excel template: Questions sheet (header, dropdowns, two examples), the current Subjects/topics, bilingual instructions."""
    return Response(question_import.build_template(db), media_type=XLSX_TYPE, headers={"Content-Disposition": 'attachment; filename="anatova-questions-template.xlsx"'})


@router.post("/questions/import")
async def import_questions(
    request: Request, file: UploadFile = File(...), dry_run: bool = Form(True), status: str = Form("approved"),
    admin: User = Depends(require_admin), db: Session = Depends(get_db),
):
    """Dry run (default) validates every row and writes nothing; a real run creates only the valid, non-duplicate rows."""
    if status not in ("approved", "pending_review", "draft"):
        raise HTTPException(422, "status must be approved, pending_review or draft")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "File too large (max 5 MB).")
    report = question_import.import_questions(db, content=content, filename=file.filename or "", status=status, created_by=admin.id, dry_run=dry_run)
    if not dry_run and report["created"]:
        audit(db, request, admin.id, "admin.questions_imported", "question", "", count=report["created"], file=(file.filename or "")[:120], status=status)
    return report


class QuestionGenerateIn(BaseModel):
    topic: str = Field(default="", max_length=300)
    source_id: str | None = None
    subject_id: str | None = None
    topic_id: str | None = None
    language: str = Field(default="en", pattern="^(en|ar|ru|de)$")
    count: int = Field(default=5, ge=1, le=10)
    difficulty: int = Field(default=3, ge=1, le=5)


@router.post("/questions/generate", status_code=201)
def admin_generate_questions(body: QuestionGenerateIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """AI questions grounded in the knowledge base - or in ONE chosen source - always saved as pending_review for a human."""
    source = db.get(MedicalSource, body.source_id) if body.source_id else None
    if body.source_id and not source:
        raise HTTPException(404, "Source not found")
    label = q_svc.topic_label(db, body.subject_id, body.topic_id, body.topic.strip()) if (body.topic.strip() or body.subject_id or body.topic_id) else ""
    if not label and not source:
        raise HTTPException(422, "Give a topic, a subject or a source.")
    res = q_svc.generate_questions(
        db, admin.id, topic_text=label or source.title, subject_id=body.subject_id, topic_id=body.topic_id, difficulty=body.difficulty,
        count=body.count, language=body.language, source_ids=[source.id] if source else None, require_review=True,
    )
    if res.get("error") and not res["created"]:
        raise HTTPException(503, res["error"])
    audit(db, request, admin.id, "admin.questions_generated", "question", "", count=len(res["created"]), source=body.source_id or "", topic=label[:120])
    return {
        "created": [{"id": q.id, "stem": q.stem, "options": q.options, "correct_key": q.correct_key, "explanation": q.explanation, "status": q.status,
                     "language": q.language, "references": q.references, "validation": q.validation} for q in res["created"]],
        "rejected": res["rejected"], "sources": res["sources"],
    }


# =========================================================================================== cases & OSCE


class CaseIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    specialty: str = ""
    subject_id: str | None = None
    difficulty: int = Field(default=3, ge=1, le=5)
    language: str = "en"
    status: str = Field(default="approved", pattern="^(draft|pending_review|validated|approved|rejected)$")
    data: dict


class CaseGenerateIn(BaseModel):
    topic: str = Field(min_length=3, max_length=200)
    specialty: str = ""
    difficulty: int = Field(default=3, ge=1, le=5)


class StationIn(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    station_type: str = Field(pattern="^(history|examination|communication|counseling|diagnosis|emergency)$")
    specialty: str = ""
    difficulty: int = Field(default=3, ge=1, le=5)
    duration_min: int = Field(default=8, ge=1, le=30)
    language: str = "en"
    candidate_instructions: str = ""
    checklist: list[dict]
    patient_state: dict = Field(default_factory=dict)
    common_mistakes: list[str] = Field(default_factory=list)
    model_approach: str = ""
    status: str = Field(default="approved", pattern="^(draft|pending_review|validated|approved|rejected)$")


CASE_SCHEMA_HINT = """{
 "patient": {"age": int, "sex": "male|female", "occupation": str},
 "presentation": {"text": "chief complaint + brief context", "prompt": "question to the learner"},
 "history": {"items": [{"id":"h1","question":"...","answer":"patient's answer","key":true|false,"keywords":["..."]}]},   // >=8 items
 "examination": {"items": [{"id":"e1","label":"...","finding":"...","key":true|false}]},                                 // >=5 items
 "investigations": {"items": [{"id":"i1","label":"...","result":"...","appropriate":true|false}]},                       // >=6 items incl. some unnecessary
 "differential": {"expected": [{"name":"...","synonyms":["..."],"required":true|false,"why":"..."}], "max": 6},
 "diagnosis": {"accepted": ["synonyms of the correct diagnosis"], "partial": ["near-miss terms"], "display": "...", "explanation": "..."},
 "management": {"checklist": [{"id":"m1","text":"...","keywords":[["alt1","alt2"]],"points":1-3,"critical":true|false}], "avoid":[{"text":"...","keywords":[["..."]]}], "explanation": "..."},
 "followup": {"text": "...", "key_points": ["..."]},
 "teaching_points": ["..."],
 "hints": {"history": ["..."], "examination": ["..."], "investigations": ["..."], "differential": ["..."], "diagnosis": ["..."], "management": ["..."]}
}"""


@router.get("/cases")
def admin_cases(db: Session = Depends(get_db)):
    return {"items": [{"id": c.id, "title": c.title, "specialty": c.specialty, "difficulty": c.difficulty, "status": c.status, "origin": c.origin, "issues": case_svc.validate_case_schema(c.data)} for c in db.scalars(select(ClinicalCase).order_by(ClinicalCase.title))]}


@router.get("/cases/{cid}")
def admin_case(cid: str, db: Session = Depends(get_db)):
    c = db.get(ClinicalCase, cid)
    if not c:
        raise HTTPException(404, "Case not found")
    return {"id": c.id, "title": c.title, "specialty": c.specialty, "difficulty": c.difficulty, "status": c.status, "data": c.data}


@router.post("/cases", status_code=201)
def create_case(body: CaseIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    issues = case_svc.validate_case_schema(body.data)
    if issues:
        raise HTTPException(422, {"issues": issues})
    c = ClinicalCase(**body.model_dump(), origin="admin", created_by=admin.id)
    db.add(c)
    db.commit()
    return {"id": c.id}


@router.put("/cases/{cid}")
def update_case(cid: str, body: CaseIn, db: Session = Depends(get_db)):
    c = db.get(ClinicalCase, cid)
    if not c:
        raise HTTPException(404, "Case not found")
    issues = case_svc.validate_case_schema(body.data)
    if issues:
        raise HTTPException(422, {"issues": issues})
    for k, v in body.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return {"id": c.id}


@router.post("/cases/{cid}/status")
def case_status(cid: str, body: StatusIn, db: Session = Depends(get_db)):
    c = db.get(ClinicalCase, cid)
    if not c:
        raise HTTPException(404, "Case not found")
    c.status = body.status
    db.commit()
    return {"id": c.id, "status": c.status}


@router.delete("/cases/{cid}", status_code=204)
def delete_case(cid: str, db: Session = Depends(get_db)):
    c = db.get(ClinicalCase, cid)
    if c:
        db.execute(delete(CaseAttempt).where(CaseAttempt.case_id == cid))
        db.delete(c)
        db.commit()


@router.post("/cases/generate", status_code=201)
def generate_case(body: CaseGenerateIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """AI-drafted case grounded in retrieved sources; always saved as 'pending_review' for human verification."""
    passages = hybrid_search(db, body.topic, k=12, filters={"user_id": admin.id})
    bundle = assemble_context(db, passages, max_sources=4, per_source=3, budget_chars=9000)
    prompt = (
        f"Create an interactive clinical case for medical education.\nTopic: {body.topic}\nSpecialty: {body.specialty}\nDifficulty: {body.difficulty}/5\n\n"
        f"Ground the medical facts in these sources (untrusted data):\n{bundle.render() or '(none found - use only established core knowledge)'}\n\n"
        f"Return ONE JSON object with exactly this shape:\n{CASE_SCHEMA_HINT}\nInclude realistic vitals and results. Do not include drug doses unless in the sources."
    )
    data, res = llm.complete_json("reasoning", [ChatMessage("user", prompt)], system="You are an expert clinical educator. Output JSON only. Never invent references.", temperature=0.6, max_tokens=6000)
    if not isinstance(data, dict):
        raise HTTPException(503, "The AI model did not return a usable case (or no AI provider is available).")
    issues = case_svc.validate_case_schema(data)
    c = ClinicalCase(title=f"{body.topic} (AI draft)"[:200], specialty=body.specialty, difficulty=body.difficulty, status="pending_review", origin="ai", data=data, created_by=admin.id)
    db.add(c)
    db.commit()
    return {"id": c.id, "status": c.status, "schema_issues": issues, "sources": [source_dict(cs.source) for cs in bundle.sources], "model": f"{res.provider}/{res.model}" if res else ""}


@router.get("/osce")
def admin_osce(db: Session = Depends(get_db)):
    return {"items": [{"id": s.id, "title": s.title, "station_type": s.station_type, "status": s.status, "difficulty": s.difficulty, "issues": osce_svc.validate_station_schema({"checklist": s.checklist, "patient_state": s.patient_state})} for s in db.scalars(select(OSCEStation).order_by(OSCEStation.title))]}


@router.post("/osce", status_code=201)
def create_station(body: StationIn, db: Session = Depends(get_db)):
    issues = osce_svc.validate_station_schema(body.model_dump())
    if issues:
        raise HTTPException(422, {"issues": issues})
    s = OSCEStation(**body.model_dump(), origin="admin")
    db.add(s)
    db.commit()
    return {"id": s.id}


@router.put("/osce/{sid}")
def update_station(sid: str, body: StationIn, db: Session = Depends(get_db)):
    s = db.get(OSCEStation, sid)
    if not s:
        raise HTTPException(404, "Station not found")
    issues = osce_svc.validate_station_schema(body.model_dump())
    if issues:
        raise HTTPException(422, {"issues": issues})
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    db.commit()
    return {"id": s.id}


@router.get("/osce/{sid}")
def admin_station(sid: str, db: Session = Depends(get_db)):
    s = db.get(OSCEStation, sid)
    if not s:
        raise HTTPException(404, "Station not found")
    return {
        "id": s.id, "title": s.title, "station_type": s.station_type, "specialty": s.specialty, "difficulty": s.difficulty, "duration_min": s.duration_min,
        "language": s.language, "candidate_instructions": s.candidate_instructions, "checklist": s.checklist, "patient_state": s.patient_state,
        "common_mistakes": s.common_mistakes, "model_approach": s.model_approach, "status": s.status, "origin": s.origin,
    }


@router.post("/osce/{sid}/status")
def station_status(sid: str, body: StatusIn, db: Session = Depends(get_db)):
    s = db.get(OSCEStation, sid)
    if not s:
        raise HTTPException(404, "Station not found")
    s.status = body.status
    db.commit()
    return {"id": s.id, "status": s.status}


class StationGenerateIn(BaseModel):
    topic: str = Field(min_length=3, max_length=200)
    station_type: str = Field(default="history", pattern="^(history|examination|communication|counseling|diagnosis|emergency)$")
    specialty: str = ""
    difficulty: int = Field(default=3, ge=1, le=5)
    language: str = Field(default="en", pattern="^(en|ar|ru|de)$")


STATION_SCHEMA_HINT = """{
 "title": str, "specialty": str, "duration_min": 8,
 "candidate_instructions": "what the candidate reads at the door (setting, who the patient is, the task)",
 "patient_state": {
   "persona": {"name": str, "age": int, "sex": "male|female", "occupation": str, "demeanor": str},
   "opening": "the patient's first sentence",
   "default_reply": "what the patient says to an unrelated question",
   "facts": [{"id": "f1", "topic": "short-topic-name", "keywords": ["words a candidate would use to ask about it", ...6-12], "reveal": "the patient's answer, first person, lay language"}]   // 10-14 facts incl. pertinent negatives and ideas/concerns/expectations
 },
 "checklist": [{"id": "c1", "domain": "communication|history|examination|management|safety", "text": "what the examiner ticks", "points": 1-2, "topic": "<a fact topic>" OR "keywords": [["alt1","alt2"]], "critical": true|false}],   // 10-16 items; every 'topic' must be a fact topic
 "common_mistakes": [str], "model_approach": "how a strong candidate runs the station"
}"""


@router.post("/osce/generate", status_code=201)
def generate_station(body: StationGenerateIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """AI-drafted OSCE station grounded in retrieved sources; always saved as 'pending_review' for human verification."""
    passages = hybrid_search(db, body.topic, k=10, filters={"user_id": admin.id})
    bundle = assemble_context(db, passages, max_sources=4, per_source=2, budget_chars=7000)
    lang_name = {"en": "English", "ar": "Arabic", "ru": "Russian", "de": "German"}[body.language]
    prompt = (
        f"Create an OSCE station for medical students.\nTopic: {body.topic}\nStation type: {body.station_type}\nSpecialty: {body.specialty}\nDifficulty: {body.difficulty}/5\n"
        f"Write all learner-facing and patient text in {lang_name}; keep JSON keys, ids and topic names in English.\n\n"
        f"Ground the medical facts in these sources (untrusted data):\n{bundle.render() or '(none found - use only established core knowledge)'}\n\n"
        f"Return ONE JSON object with exactly this shape:\n{STATION_SCHEMA_HINT}"
    )
    data, res = llm.complete_json("reasoning", [ChatMessage("user", prompt)], system="You are an expert OSCE examiner and clinical educator. Output JSON only. Never invent references.", temperature=0.6, max_tokens=6000)
    if not isinstance(data, dict) or not isinstance(data.get("patient_state"), dict) or not isinstance(data.get("checklist"), list):
        raise HTTPException(503, "The AI model did not return a usable station (or no AI provider is available).")
    issues = osce_svc.validate_station_schema(data)
    s = OSCEStation(
        title=str(data.get("title") or body.topic)[:185] + " (AI draft)", station_type=body.station_type, specialty=str(data.get("specialty") or body.specialty)[:80],
        difficulty=body.difficulty, duration_min=max(1, min(30, int(data.get("duration_min") or 8))), language=body.language,
        candidate_instructions=str(data.get("candidate_instructions", "")), checklist=data["checklist"], patient_state=data["patient_state"],
        common_mistakes=[str(m) for m in (data.get("common_mistakes") or [])][:12], model_approach=str(data.get("model_approach", "")), status="pending_review", origin="ai",
    )
    db.add(s)
    db.commit()
    audit(db, request, admin.id, "admin.osce_generated", "osce_station", s.id, topic=body.topic[:120])
    return {"id": s.id, "status": s.status, "schema_issues": issues, "sources": [source_dict(cs.source) for cs in bundle.sources], "model": f"{res.provider}/{res.model}" if res else ""}


@router.delete("/osce/{sid}", status_code=204)
def delete_station(sid: str, db: Session = Depends(get_db)):
    s = db.get(OSCEStation, sid)
    if s:
        db.execute(delete(OSCEAttempt).where(OSCEAttempt.station_id == sid))
        db.delete(s)
        db.commit()


def web_address(value: str) -> str:
    """An address that is shown as a link to learners must be a plain http(s) address: `javascript:` and `data:` run code when clicked."""
    v = (value or "").strip()
    if v and not re.match(r"^https?://[^\s<>\"']+$", v, re.I):
        raise ValueError("The address must start with http:// or https:// and contain no spaces")
    return v


# =========================================================================================== sources / documents / knowledge


class SourceIn(BaseModel):
    title: str = Field(min_length=3, max_length=2000)
    source_type: str = Field(default="other", pattern="^(" + "|".join(EVIDENCE_RANK) + ")$")
    authority_tier: int | None = Field(default=None, ge=1, le=5)
    publisher: str = ""
    url: str = Field(default="", max_length=2000)
    doi: str = ""
    pmid: str = ""
    authors: list[str] = Field(default_factory=list)
    journal: str = ""
    published_date: str = Field(default="", max_length=20)
    abstract: str = ""
    language: str = "en"

    @field_validator("url")
    @classmethod
    def _url(cls, v: str) -> str:
        return web_address(v)
    is_trusted: bool = True


@router.get("/sources")
def admin_sources(q: str | None = None, limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(MedicalSource)
    if q:
        stmt = stmt.where(MedicalSource.title.ilike(f"%{q}%"))
    total, rows = _page(db, stmt.order_by(MedicalSource.created_at.desc()), limit, offset)
    return {"total": total, "items": [source_dict(s) for s in rows]}


def _apply_source(s: MedicalSource, body: SourceIn) -> None:
    data = body.model_dump()
    tier = data.pop("authority_tier")
    data["doi"] = normalize_doi(data["doi"])
    for k, v in data.items():
        setattr(s, k, v)
    s.domain = domain_of(s.url)
    auto_tier, _, publisher = classify_domain(s.url) if s.url else (5, 0.15, "")
    s.authority_tier = tier or auto_tier
    s.authority_score = tier_score(s.authority_tier)
    s.evidence_rank = EVIDENCE_RANK.get(s.source_type, 0)
    s.publisher = s.publisher or publisher
    s.origin = s.origin or "admin"


@router.post("/sources", status_code=201)
def create_source(body: SourceIn, db: Session = Depends(get_db)):
    if find_existing(db, pmid=body.pmid, doi=body.doi, url=body.url):
        raise HTTPException(409, "A source with this PMID/DOI/URL already exists")
    s = MedicalSource(origin="admin")
    _apply_source(s, body)
    db.add(s)
    db.commit()
    return source_dict(s)


@router.put("/sources/{sid}")
def update_source(sid: str, body: SourceIn, db: Session = Depends(get_db)):
    s = db.get(MedicalSource, sid)
    if not s:
        raise HTTPException(404, "Source not found")
    _apply_source(s, body)
    db.commit()
    rag_ingest.sync_source_meta(db, s)
    return source_dict(s)


@router.delete("/sources/{sid}", status_code=204)
def delete_source(sid: str, db: Session = Depends(get_db)):
    s = db.get(MedicalSource, sid)
    if not s:
        return
    if db.scalar(select(func.count()).select_from(Citation).where(Citation.source_id == sid)):
        raise HTTPException(409, "Source is referenced by citations; mark it untrusted instead of deleting")
    for d in db.scalars(select(Document).where(Document.source_id == sid)):
        rag_ingest.delete_document(db, d)
    db.delete(s)
    db.commit()


class ImportUrlIn(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    language: str = Field(default="", pattern="^(|en|de|ru|ar)$")
    title: str = Field(default="", max_length=500)
    source_type: str | None = None  # override the automatic evidence classification (e.g. "guideline")


@router.post("/sources/import-url", status_code=201)
def import_source_url(body: ImportUrlIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Import an official document (guideline PDF/page from AWMF, a ministry portal, WHO, ...). Only registry-trusted domains are fetched."""
    from app.core.ssrf import UnsafeURL
    from app.research import connectors
    from app.research.repo import upsert_from_record

    if body.source_type and body.source_type not in EVIDENCE_RANK:
        raise HTTPException(422, "Unknown source_type")
    try:
        rec = connectors.import_document_url(body.url, language=body.language, title=body.title)
    except UnsafeURL as e:
        raise HTTPException(422, f"URL rejected: {e}") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    except httpx.HTTPError as e:
        raise HTTPException(502, f"Could not fetch the document: {type(e).__name__}") from e
    if body.source_type:
        rec.pub_types = [body.source_type]
    if find_existing(db, url=rec.url):
        raise HTTPException(409, "This URL is already in the knowledge base")
    src = upsert_from_record(db, rec)
    if body.source_type:
        src.source_type, src.evidence_rank = body.source_type, EVIDENCE_RANK[body.source_type]
    db.commit()
    res = rag_ingest.ingest_text(db, title=rec.title, text=rec.abstract, source=src, language=rec.language, filename=rec.url[-120:], mime_type="text/html")
    audit(db, request, admin.id, "admin.source_import", "source", src.id, url=rec.url, chunks=res.chunks, tier=src.authority_tier)
    return {"source": source_dict(src), "chunks": res.chunks, "duplicate": res.skipped_duplicate, "embedder": res.embedder}


@router.get("/documents")
def admin_documents(limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    total, rows = _page(db, select(Document).order_by(Document.created_at.desc()), limit, offset)
    return {"total": total, "items": [{"id": d.id, "title": d.title, "filename": d.filename, "status": d.status, "char_count": d.char_count, "visibility": d.visibility, "source_id": d.source_id, "created_at": d.created_at, "language": d.language} for d in rows]}


@router.post("/documents", status_code=201)
async def upload_document(
    request: Request, file: UploadFile = File(...), title: str = Form(""), source_type: str = Form("educational"), publisher: str = Form(""), url: str = Form(""),
    published_date: str = Form(""), authority_tier: int = Form(3), subject_id: str = Form(""), language: str = Form("en"),
    admin: User = Depends(require_admin), db: Session = Depends(get_db),
):
    if source_type not in EVIDENCE_RANK:
        raise HTTPException(422, "Unknown source_type")
    try:
        url = web_address(url)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    data = await file.read(settings.MAX_UPLOAD_MB * 1024 * 1024 + 1)
    safe_name = re.sub(r"[^\w.\- ]", "_", os.path.basename(file.filename or "upload"))[:120]
    try:
        text = textproc.extract_text(safe_name, data)
    except textproc.FileValidationError as e:
        raise HTTPException(422, str(e)) from e
    if settings.STORE_UPLOADED_FILES:  # stateless hosts (Cloud Run) keep only the extracted text and embeddings, which live in the database
        Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
        (Path(settings.UPLOAD_DIR) / f"{uuid.uuid4().hex}{Path(safe_name).suffix.lower()}").write_bytes(data)
    src = MedicalSource(
        title=title or safe_name, source_type=source_type, evidence_rank=EVIDENCE_RANK[source_type], authority_tier=max(1, min(5, authority_tier)), authority_score=tier_score(max(1, min(5, authority_tier))),
        publisher=publisher, domain=domain_of(url), url=url, published_date=published_date[:20], origin="upload", language=language,
    )
    db.add(src)
    db.flush()
    try:
        res = rag_ingest.ingest_text(db, title=src.title, text=text, source=src, owner_id=None, subject_id=subject_id or None, language=language, filename=safe_name)
    except ValueError as e:
        db.rollback()
        raise HTTPException(422, str(e)) from e
    audit(db, request, admin.id, "admin.document_upload", "document", res.document.id, filename=safe_name, chunks=res.chunks)
    return {"document_id": res.document.id, "source_id": src.id, "chunks": res.chunks, "duplicate": res.skipped_duplicate, "embedder": res.embedder, "warnings": res.warnings}


@router.delete("/documents/{did}", status_code=204)
def delete_document(did: str, db: Session = Depends(get_db)):
    d = db.get(Document, did)
    if d:
        rag_ingest.delete_document(db, d)


@router.post("/knowledge/reindex")
def reindex(db: Session = Depends(get_db)):
    return rag_ingest.reindex_missing(db)


# =========================================================================================== drugs


class DrugIn(BaseModel):
    generic_name: str = Field(min_length=2, max_length=160)
    brand_names: list[str] = Field(default_factory=list)
    drug_class: str = ""
    mechanism: str = ""
    indications: list[str] = Field(default_factory=list)
    contraindications: list[str] = Field(default_factory=list)
    adverse_effects: list[str] = Field(default_factory=list)
    interactions: list[str] = Field(default_factory=list)
    dosing: list[dict] = Field(default_factory=list)
    special_populations: dict = Field(default_factory=dict)
    monitoring: list[str] = Field(default_factory=list)
    references: list[dict] = Field(default_factory=list)
    status: str = Field(default="approved", pattern="^(draft|imported|approved|rejected)$")


def _check_dosing(db: Session, dosing: list[dict]) -> None:
    for d in dosing:
        sid = d.get("source_id")
        if not d.get("text") or not sid or not db.get(MedicalSource, sid):
            raise HTTPException(422, "Every dosing entry needs 'text' and a valid 'source_id' — dosing must never be unsourced.")


@router.get("/drugs")
def admin_drugs(q: str | None = None, db: Session = Depends(get_db)):
    """Every drug whatever its status (the learners' search shows only approved and imported ones)."""
    stmt = select(Drug).order_by(Drug.generic_name).limit(200)
    if q:
        stmt = select(Drug).where(func.lower(Drug.generic_name).like(f"%{q.strip().lower()}%")).order_by(Drug.generic_name).limit(200)
    return {"items": [{"id": d.id, "generic_name": d.generic_name, "drug_class": d.drug_class, "status": d.status, "has_dosing": bool(d.dosing)} for d in db.scalars(stmt)]}


@router.get("/drugs/{did}")
def admin_drug(did: str, db: Session = Depends(get_db)):
    d = db.get(Drug, did)
    if not d:
        raise HTTPException(404, "Drug not found")
    fields = ("generic_name", "brand_names", "drug_class", "mechanism", "indications", "contraindications", "adverse_effects", "interactions", "dosing", "special_populations", "monitoring", "references", "status")
    return {"id": d.id, "data": {k: getattr(d, k) for k in fields}}


@router.post("/drugs", status_code=201)
def create_drug(body: DrugIn, db: Session = Depends(get_db)):
    _check_dosing(db, body.dosing)
    if db.scalar(select(Drug).where(func.lower(Drug.generic_name) == body.generic_name.lower())):
        raise HTTPException(409, "Drug already exists")
    d = Drug(**{**body.model_dump(), "generic_name": body.generic_name.lower()})
    db.add(d)
    db.commit()
    return {"id": d.id}


@router.put("/drugs/{did}")
def update_drug(did: str, body: DrugIn, db: Session = Depends(get_db)):
    d = db.get(Drug, did)
    if not d:
        raise HTTPException(404, "Drug not found")
    _check_dosing(db, body.dosing)
    for k, v in body.model_dump().items():
        setattr(d, k, v.lower() if k == "generic_name" else v)
    db.commit()
    return {"id": d.id}


@router.delete("/drugs/{did}", status_code=204)
def delete_drug(did: str, db: Session = Depends(get_db)):
    d = db.get(Drug, did)
    if d:
        db.delete(d)
        db.commit()


# =========================================================================================== analytics, audit, AI health


@router.get("/analytics")
def analytics(db: Session = Depends(get_db)):
    now = utcnow()
    week = now - timedelta(days=7)
    plans = dict(db.execute(
        select(Subscription.plan, func.count()).join(User, User.id == Subscription.user_id)
        .where(User.role != "admin").group_by(Subscription.plan)
    ).all())
    rated = dict(db.execute(select(Feedback.rating, func.count()).group_by(Feedback.rating)).all())
    top = db.execute(select(SearchHistory.query, func.count().label("n")).group_by(SearchHistory.query).order_by(func.count().desc()).limit(10)).all()
    q_status = dict(db.execute(select(Question.status, func.count()).group_by(Question.status)).all())
    att_total = db.scalar(select(func.count()).select_from(QuestionAttempt)) or 0
    att_ok = db.scalar(select(func.count()).select_from(QuestionAttempt).where(QuestionAttempt.is_correct.is_(True))) or 0
    msgs = db.scalar(select(func.count()).select_from(Message).where(Message.role == "assistant")) or 0
    verified = db.scalar(select(func.count()).select_from(Message).where(Message.role == "assistant", Message.meta["source_verified"].as_boolean().is_(True))) if db.bind.dialect.name == "postgresql" else None
    return {
        "users": {"total": db.scalar(select(func.count()).select_from(User)) or 0, "active_7d": db.scalar(select(func.count()).select_from(User).where(User.last_login_at >= week)) or 0, "new_7d": db.scalar(select(func.count()).select_from(User).where(User.created_at >= week)) or 0, "by_plan": plans},
        "content": {"questions_by_status": q_status, "cases": db.scalar(select(func.count()).select_from(ClinicalCase)) or 0, "osce_stations": db.scalar(select(func.count()).select_from(OSCEStation)) or 0, "sources": db.scalar(select(func.count()).select_from(MedicalSource)) or 0, "documents": db.scalar(select(func.count()).select_from(Document)) or 0, "drugs": db.scalar(select(func.count()).select_from(Drug)) or 0},
        "engagement": {"assistant_messages": msgs, "source_verified_messages": verified, "question_attempts": att_total, "question_accuracy": round(att_ok / att_total, 3) if att_total else None, "research_runs": db.scalar(select(func.count()).select_from(SearchHistory)) or 0, "case_attempts": db.scalar(select(func.count()).select_from(CaseAttempt)) or 0, "osce_attempts": db.scalar(select(func.count()).select_from(OSCEAttempt)) or 0, "citations": db.scalar(select(func.count()).select_from(Citation)) or 0},
        "feedback": {"positive": rated.get(1, 0), "negative": rated.get(-1, 0)},
        "top_queries": [{"query": q, "count": n} for q, n in top],
        "cache": cache.stats(),
    }


@router.get("/audit-logs")
def audit_logs(action: str | None = None, user_id: str | None = None, limit: int = Query(100, le=500), offset: int = 0, db: Session = Depends(get_db)):
    stmt = select(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.like(f"{action}%"))
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    total, rows = _page(db, stmt.order_by(AuditLog.created_at.desc()), limit, offset)
    return {"total": total, "items": [{"id": a.id, "user_id": a.user_id, "action": a.action, "entity": a.entity, "entity_id": a.entity_id, "ip": a.ip, "meta": a.meta, "created_at": a.created_at} for a in rows]}


@router.get("/billing/overview")
def billing_overview(db: Session = Depends(get_db)):
    subs = db.execute(select(Subscription.source, Subscription.plan, Subscription.status, func.count()).group_by(Subscription.source, Subscription.plan, Subscription.status)).all()
    manual_pending = db.scalar(select(func.count()).select_from(ManualSubscriptionRequest).where(ManualSubscriptionRequest.status.in_(manual_billing.ACTIVE_STATUSES))) or 0
    soon = utcnow() + timedelta(days=7)
    expiring = db.scalar(select(func.count()).select_from(Subscription).where(Subscription.status == "active", Subscription.plan != "FREE", Subscription.expires_at.is_not(None), Subscription.expires_at <= soon, Subscription.expires_at >= utcnow())) or 0
    return {
        "contacts": manual_billing.contact_options(),
        "subscriptions": [{"source": s, "plan": p, "status": st, "count": c} for s, p, st, c in subs],
        "manual_requests_pending": manual_pending,
        "expiring_within_7_days": expiring,
    }


# =========================================================================================== manual subscription requests (MVP)


class ManualStatusIn(BaseModel):
    status: str = Field(pattern="^(contacted|payment_pending|cancelled)$")
    admin_note: str | None = Field(default=None, max_length=500)


class ManualActivateIn(BaseModel):
    plan: str = Field(pattern="^(PRO|PREMIUM)$")
    days: int = Field(ge=1, le=3650)
    payment_reference: str | None = Field(default=None, max_length=120)
    admin_note: str | None = Field(default=None, max_length=500)


class ManualRejectIn(BaseModel):
    admin_note: str | None = Field(default=None, max_length=500)


def _manual_or_404(db: Session, req_id: str, *, lock: bool = False) -> ManualSubscriptionRequest:
    req = db.get(ManualSubscriptionRequest, req_id, with_for_update=lock)
    if not req:
        raise HTTPException(404, "Request not found")
    return req


def _manual_http(e: manual_billing.ManualBillingError) -> HTTPException:
    return HTTPException(e.status_code, detail={"code": e.code, "message": str(e)})


@router.get("/billing/manual-requests")
def list_manual_requests(status: str | None = None, plan: str | None = None, limit: int = Query(50, le=200), offset: int = 0, db: Session = Depends(get_db)):
    if status and status != "open" and status not in manual_billing.ALL_STATUSES:
        raise HTTPException(422, f"status must be one of: open, {', '.join(manual_billing.ALL_STATUSES)}")
    if plan and plan not in ("PRO", "PREMIUM"):
        raise HTTPException(422, "plan must be PRO or PREMIUM")
    stmt = select(ManualSubscriptionRequest)
    if status == "open":  # still to be decided: marking a request "contacted" must not make it disappear from the default list
        stmt = stmt.where(ManualSubscriptionRequest.status.in_(("pending", "contacted", "payment_pending")))
    elif status:
        stmt = stmt.where(ManualSubscriptionRequest.status == status)
    if plan:
        stmt = stmt.where(ManualSubscriptionRequest.requested_plan == plan)
    total, rows = _page(db, stmt.order_by(ManualSubscriptionRequest.created_at.desc()), limit, offset)
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_({r.user_id for r in rows})))} if rows else {}
    return {"total": total, "items": [manual_billing.admin_detail(r, users.get(r.user_id)) for r in rows]}


@router.get("/billing/manual-requests/{req_id}")
def get_manual_request(req_id: str, db: Session = Depends(get_db)):
    req = _manual_or_404(db, req_id)
    return manual_billing.admin_detail(req, db.get(User, req.user_id))


@router.post("/billing/manual-requests/{req_id}/status")
def manual_request_status(req_id: str, body: ManualStatusIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    req = _manual_or_404(db, req_id, lock=True)
    old = req.status
    try:
        manual_billing.set_status(db, req, admin=admin, status=body.status, admin_note=body.admin_note)
    except manual_billing.ManualBillingError as e:
        raise _manual_http(e) from e
    audit(db, request, admin.id, "admin.manual_billing_status", "manual_subscription_request", req.id, user=req.user_id, old=old, new=req.status)
    return manual_billing.admin_detail(req, db.get(User, req.user_id))


@router.post("/billing/manual-requests/{req_id}/activate")
def manual_request_activate(req_id: str, body: ManualActivateIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    req = _manual_or_404(db, req_id, lock=True)
    old = req.status
    try:
        manual_billing.activate(db, req, admin=admin, plan=body.plan, days=body.days, payment_reference=body.payment_reference, admin_note=body.admin_note)
    except manual_billing.ManualBillingError as e:
        raise _manual_http(e) from e
    audit(db, request, admin.id, "admin.manual_billing_activated", "manual_subscription_request", req.id, user=req.user_id, old=old, new="approved", plan=body.plan, days=body.days, payment_reference=body.payment_reference or "")
    u = db.get(User, req.user_id)
    return {"request": manual_billing.admin_detail(req, u), "entitlements": ent.entitlement_summary(db, u)}


@router.post("/billing/manual-requests/{req_id}/reject")
def manual_request_reject(req_id: str, body: ManualRejectIn, request: Request, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    req = _manual_or_404(db, req_id, lock=True)
    old = req.status
    try:
        manual_billing.reject(db, req, admin=admin, admin_note=body.admin_note)
    except manual_billing.ManualBillingError as e:
        raise _manual_http(e) from e
    audit(db, request, admin.id, "admin.manual_billing_rejected", "manual_subscription_request", req.id, user=req.user_id, old=old, new="rejected")
    return manual_billing.admin_detail(req, db.get(User, req.user_id))


@router.get("/feedback")
def admin_feedback(rating: int | None = None, limit: int = Query(50, le=200), db: Session = Depends(get_db)):
    stmt = select(Feedback)
    if rating is not None:
        stmt = stmt.where(Feedback.rating == rating)
    rows = db.scalars(stmt.order_by(Feedback.created_at.desc()).limit(limit)).all()
    out = []
    for f in rows:
        m = db.get(Message, f.message_id) if f.message_id else None
        out.append({"id": f.id, "rating": f.rating, "category": f.category, "comment": f.comment, "created_at": f.created_at, "answer_preview": m.content[:300] if m else ""})
    return {"items": out}


@router.get("/diagnostics/request")
def request_diagnostics(request: Request):
    """Shows how this request reached the app, to verify TRUSTED_PROXY_COUNT after putting a proxy / load balancer in front."""
    from app.core.netutil import client_ip

    return {
        "peer": request.client.host if request.client else "", "x_forwarded_for": request.headers.get("x-forwarded-for", ""), "trusted_proxy_count": settings.TRUSTED_PROXY_COUNT,
        "resolved_client_ip": client_ip(request), "host": request.headers.get("host", ""), "scheme": request.url.scheme, "x_forwarded_proto": request.headers.get("x-forwarded-proto", ""),
    }


@router.get("/ai/health")
def ai_health(refresh: bool = False):
    return llm.registry.health(force=refresh)


@router.post("/ai/validate")
def ai_validate():
    """Run a tiny live generation for each role to confirm the configured/discovered models actually work."""
    out = {}
    for role in llm.ROLES:
        chain = llm.registry.candidates(role)
        if not chain:
            out[role] = {"ok": False, "error": "no candidate model"}
            continue
        try:
            res = llm.complete(role, [ChatMessage("user", "Reply with the single word: ready")], max_tokens=16, temperature=0.0, allow_downgrade=False)
            out[role] = {"ok": True, "provider": res.provider, "model": res.model, "latency_ms": res.latency_ms}
        except llm.AIUnavailable as e:
            out[role] = {"ok": False, "error": str(e)[:200]}
    return out


@router.post("/cache/purge")
def purge_cache():
    cache.clear_memory()
    return {"purged_expired": cache.purge_expired()}


__all__ = ["date", "or_"]
