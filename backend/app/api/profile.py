from __future__ import annotations

from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.languages import ACTIVE_LANGUAGE_PATTERN, active_language, question_languages
from app.ai.router import registry
from app.api.auth import profile_out
from app.core.config import settings
from app.core.deps import audit, feature_required, get_current_user
from app.core.security import utcnow
from app.db.models import Conversation, Flashcard, Profile, Progress, Question, StudyPlan, Subject, Subscription, Topic, User
from app.db.session import get_db
from app.services import entitlements as ent
from app.services.learner_prefs import validate_preferences
from app.services.question_variants import preferred_variant_ids
from app.services import manual_billing
from app.services import progress as prog
from app.seed.curriculum_2026_12 import TOPIC_RU, guidance_for

router = APIRouter(tags=["profile"])

PLAN_INFO = {
    "FREE": {"tagline": "Start: play, compete, come back every day", "highlights": ["Weekly challenge and study groups", "Case of the day with a streak", "A free first station of each doctor-language conversation", "Language selection (EN / RU)"]},
    "PRO": {"tagline": "Study: everything for the written exams", "highlights": ["Everything in Free", "Question banks, exams, adaptive and review practice", "Mistake notebook with flashcards made from your mistakes", "Study plan and progress analytics", "Medical search, research mode and cited sources"]},
    "PREMIUM": {"tagline": "Clinical: turn knowledge into practice", "highlights": ["Everything in Pro", "Interactive clinical cases and OSCE", "All Russian clinical conversation stations", "AI-generated questions and the strongest AI model", "Voice and personalization", "Anatomy module (planned)"]},
}


class ProfileIn(BaseModel):
    full_name: str | None = Field(default=None, max_length=120)
    level: str | None = Field(default=None, pattern="^(premed|student|intern|resident|doctor)$")
    specialty: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)
    learning_style: str | None = Field(default=None, pattern="^(visual|concise|detailed|clinical|balanced)$")
    country: str | None = Field(default=None, max_length=60)
    target_exam: str | None = Field(default=None, max_length=40)
    university: str | None = Field(default=None, max_length=120)
    exam_date: date | None = None
    theme: str | None = Field(default=None, pattern="^(light|dark|system)$")
    daily_goal_minutes: int | None = Field(default=None, ge=5, le=960)
    preferences: dict | None = None


class PlanChangeIn(BaseModel):
    plan: str = Field(pattern="^(FREE|PRO|PREMIUM)$")


@router.get("/health")
def health(db: Session = Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "app": settings.APP_NAME}  # public: no environment name, no database type (those are in the admin diagnostics)


@router.get("/profile")
def get_profile(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return profile_out(db.get(Profile, user.id))


@router.put("/profile")
def update_profile(body: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.get(Profile, user.id)
    data = body.model_dump(exclude_unset=True)
    if "preferences" in data and data["preferences"] is not None:
        try:
            patch = validate_preferences(data["preferences"])
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        merged = {**(p.preferences or {}), **patch}
        data["preferences"] = {k: v for k, v in merged.items() if v is not None}  # null in the patch clears a preference
    for k, v in data.items():
        if v is not None or k == "exam_date":
            setattr(p, k, v.strip() if isinstance(v, str) else v)
    db.commit()
    return profile_out(p)


@router.get("/subjects")
def subjects(lang: str | None = None, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    profile = db.get(Profile, user.id)
    selected = active_language(lang or (profile.language if profile else None))
    codes = question_languages(selected)
    eligible = select(Question).where(Question.status == "approved", Question.language.in_(codes))
    ids = preferred_variant_ids(eligible, selected) if len(codes) > 1 else eligible.with_only_columns(Question.id)
    rows = db.execute(select(Question.subject_id, Question.topic_id, func.count()).where(
        Question.id.in_(ids),
    ).group_by(Question.subject_id, Question.topic_id)).all()
    counts, topic_counts, topics_by_subject = {}, {}, {}
    for sid, tid, value in rows:
        counts[sid] = counts.get(sid, 0) + value
        if tid:
            topic_counts[tid] = topic_counts.get(tid, 0) + value
    for topic in db.scalars(select(Topic).order_by(Topic.name)):
        topics_by_subject.setdefault(topic.subject_id, []).append(topic)
    from app.services.lessons import published_topics

    lesson_slugs = published_topics(db)
    from app.services.guides import load_all as load_guides

    guide_keys = load_guides()
    ar_keys = {k for k, g in guide_keys.items() if "ar" in g}
    out = []
    for s in db.scalars(select(Subject).order_by(Subject.sort_order, Subject.name)):
        tr = (s.translations or {}).get(selected, {})
        out.append(
            {
                "id": s.id, "slug": s.slug, "name": tr.get("name", s.name), "name_en": s.name, "description": tr.get("description", s.description), "icon": s.icon,
                "question_count": counts.get(s.id, 0), "guidance": guidance_for(s.slug),
                "topics": [{"id": t.id, "name": t.name, "name_ru": TOPIC_RU.get(s.slug, {}).get(t.name), "slug": t.slug,
                            "specialty": t.specialty, "question_count": topic_counts.get(t.id, 0), "lesson_slug": lesson_slugs.get((s.slug, t.slug)), "has_guide": (s.slug, t.slug) in guide_keys, "has_guide_ar": (s.slug, t.slug) in ar_keys} for t in topics_by_subject.get(s.id, [])],
            }
        )
    return {"items": out}


@router.get("/subscription")
def subscription(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    plans = []
    for name in ent.PLANS:
        feats = [f for f, mp in ent.FEATURE_MIN_PLAN.items() if ent.PLAN_RANK[name] >= ent.PLAN_RANK[mp]]
        price = "" if settings.PUBLIC_PREVIEW_ONLY or settings.DAILY_FX_PRICING else {"PRO": settings.MANUAL_PRICE_PRO, "PREMIUM": settings.MANUAL_PRICE_PREMIUM}.get(name, "")
        plans.append({"plan": name, **PLAN_INFO[name], "price": price, "features": [{"key": f, "label": ent.FEATURE_LABELS[f]} for f in feats], "quotas": ent.QUOTAS[name]})
    my_manual = [manual_billing.user_summary(req) for req in manual_billing.my_active_requests(db, user)]
    return {
        "current": {**ent.entitlement_summary(db, user), "status": sub.status if sub else "active", "source": sub.source if sub else "default", "started_at": sub.started_at if sub else None},
        "billing": ent.billing_summary(db, user),
        "plans": plans, "payments_mode": settings.PAYMENTS_MODE, "planned_features": ent.PLANNED_FEATURES,
        "manual_billing": manual_billing.config_for_user(), "manual_requests": my_manual, "manual_request": my_manual[0] if my_manual else None,
    }


@router.post("/subscription/change")
def change_plan(body: PlanChangeIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Development/demo only ('simulated' mode): records a plan switch directly. Real plans are activated by an admin."""
    if settings.PUBLIC_PREVIEW_ONLY or settings.is_production or settings.PAYMENTS_MODE != "simulated":
        raise HTTPException(501, "Plans are activated by an administrator after payment: send a subscription request from the subscription page.")
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    old = sub.plan if sub else "FREE"
    if not sub:
        sub = Subscription(user_id=user.id)
        db.add(sub)
    sub.plan, sub.status, sub.source, sub.started_at = body.plan, "active", "simulated" if body.plan != "FREE" else "default", utcnow()
    sub.expires_at = utcnow() + timedelta(days=30) if body.plan != "FREE" else None
    db.commit()
    audit(db, request, user.id, "subscription.change", "subscription", sub.id, old=old, new=body.plan, simulated=True)
    return ent.entitlement_summary(db, user)


@router.get("/dashboard/summary")
def dashboard_summary(tz: int = Query(0, ge=-840, le=840, description="client UTC offset in minutes (east positive)"), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convs = db.scalars(select(Conversation).where(Conversation.user_id == user.id, Conversation.mode == "chat", Conversation.archived.is_(False)).order_by(Conversation.updated_at.desc()).limit(5)).all()
    summary = ent.entitlement_summary(db, user)
    out = {"entitlements": summary, "recent_conversations": [{"id": c.id, "title": c.title, "updated_at": c.updated_at} for c in convs], "conversation_count": db.scalar(select(func.count()).select_from(Conversation).where(Conversation.user_id == user.id, Conversation.mode == "chat")) or 0}
    if "progress" in summary["features"]:
        out["analytics"] = prog.dashboard(db, user.id, days=14, tz_offset_minutes=tz)
    return out


@router.get("/progress/dashboard")
def progress_dashboard(days: int = Query(30, ge=7, le=180), tz: int = Query(0, ge=-840, le=840), user: User = Depends(feature_required("progress")), db: Session = Depends(get_db)):
    return prog.dashboard(db, user.id, days, tz_offset_minutes=tz)


@router.get("/progress/recommendations")
def recommendations(user: User = Depends(feature_required("personalization")), db: Session = Depends(get_db)):
    """Personalised next actions derived from measured performance (no generative model involved)."""
    dash = prog.dashboard(db, user.id, days=30)
    recs = []
    if dash["totals"]["cards_due"]:
        recs.append({"kind": "flashcards", "priority": 1, "title": f"Review {dash['totals']['cards_due']} due flashcards", "reason": "Spaced repetition works best when reviews are on time.", "code": "flashcards_due", "params": {"n": dash["totals"]["cards_due"]}})
    for t in dash["weak_topics"][:3]:
        recs.append({"kind": "questions", "priority": 2, "title": f"Practice {t['name']}", "reason": f"Accuracy is {round(t['accuracy'] * 100)}% over {t['answered']} questions.", "topic_id": t["topic_id"], "code": "practice_topic", "params": {"name": t["name"], "pct": round(t["accuracy"] * 100), "answered": t["answered"]}})
    weak_subj = [s for s in dash["subjects"] if s["accuracy"] is not None and s["answered"] >= 5 and s["accuracy"] < 0.65]
    for s in weak_subj[:2]:
        recs.append({"kind": "study", "priority": 3, "title": f"Revisit {s['name']} fundamentals", "reason": f"Subject accuracy is {round(s['accuracy'] * 100)}%.", "subject_id": s["subject_id"], "code": "revisit_subject", "params": {"name": s["name"], "pct": round(s["accuracy"] * 100)}})
    if dash["totals"]["questions"] < 20:
        recs.append({"kind": "questions", "priority": 4, "title": "Answer 20 adaptive questions", "reason": "More data lets ANATOVA personalise difficulty and revision priorities.", "code": "adaptive_questions", "params": {}})
    goal_gap = [g for g in dash["goals"] if not g["achieved"]]
    for g in goal_gap[:2]:
        recs.append({"kind": g["kind"], "priority": 5, "title": f"{g['target'] - g['current']} more {g['kind']} to reach your {g['period']} goal", "reason": "Goal in progress.", "code": "goal_gap", "params": {"n": g["target"] - g["current"], "kind": g["kind"], "period": g["period"]}})
    if dash["exam"]["days_left"] is not None and dash["exam"]["days_left"] < 30:
        recs.append({"kind": "mock", "priority": 2, "title": f"Take a timed mock exam ({dash['exam']['days_left']} days to {dash['exam']['name'] or 'your exam'})", "reason": "Exam is approaching.", "code": "mock_exam", "params": {"days": dash["exam"]["days_left"], "exam": dash["exam"]["name"] or ""}})
    plan = db.scalar(select(StudyPlan).where(StudyPlan.user_id == user.id, StudyPlan.status == "active"))
    if not plan:
        recs.append({"kind": "study_plan", "priority": 4, "title": "Create a study plan", "reason": "A schedule with daily targets improves consistency.", "code": "create_plan", "params": {}})
    recs.sort(key=lambda r: r["priority"])
    return {"items": recs[:8]}


@router.get("/ai/status")
def ai_status(user: User = Depends(get_current_user)):
    h = registry.health()
    for p in h["providers"].values():
        p.pop("error", None)  # do not leak upstream error text to end users
    return h


__all__ = ["Flashcard", "Progress"]
