"""Plans, feature entitlements (with per-user overrides) and daily usage quotas."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import Entitlement, Subscription, UsageCounter, User

PLANS = ("FREE", "PRO", "PREMIUM")
PLAN_RANK = {p: i for i, p in enumerate(PLANS)}
PAID = ("PRO", "PREMIUM")

# feature -> minimum plan
#   FREE    "Start":    what brings a student back every day and brings the next student: the weekly challenge, study groups, a daily case with a streak, and a free
#                       first station of each German / Russian doctor conversation.
#   PRO     "Study":    everything for the written exams: question banks, exams, adaptive and review practice, the mistake notebook (with flashcards made from the
#                       mistakes), study plan, progress, medical sources and search.
#   PREMIUM "Clinical": what turns knowledge into practice: clinical cases, OSCE, all the doctor-language conversations (German, Russian), AI-generated questions,
#                       the strongest AI model, voice and personalization.
FEATURE_MIN_PLAN: dict[str, str] = {
    # FREE
    "chat": "FREE",
    "chat_history": "FREE",
    "language": "FREE",
    "challenge": "FREE",
    "groups": "FREE",
    "daily": "FREE",
    "referral": "FREE",
    # PRO
    "exams": "PRO",
    "sources": "PRO",
    "search": "PRO",
    "research": "PRO",
    "question_bank": "PRO",
    "live_literature": "PRO",
    "notebook": "PRO",
    "mcq": "PRO",
    "flashcards": "PRO",
    "study_plan": "PRO",
    "progress": "PRO",
    # PREMIUM
    "advanced_ai": "PREMIUM",
    "mcq_generate": "PREMIUM",
    "cases": "PREMIUM",
    "osce": "PREMIUM",
    "fsp": "PREMIUM",  # German and Russian doctor conversations; the first station of each language is a free preview for everyone
    "voice": "PREMIUM",
    "personalization": "PREMIUM",
}
PLANNED_FEATURES = ["anatomy"]  # announced, not yet built

FEATURE_LABELS = {
    "chat": "AI medical chat (basic answers)",
    "chat_history": "Chat history",
    "language": "Language selection",
    "exams": "Exam preparation",
    "sources": "Medical sources & citations",
    "search": "Medical search",
    "research": "Research mode",
    "question_bank": "Advanced question banks",
    "live_literature": "Live literature retrieval (PubMed / Europe PMC)",
    "advanced_ai": "Advanced AI (strongest reasoning model)",
    "mcq": "Adaptive MCQs & review",
    "mcq_generate": "AI-assisted practice questions",
    "cases": "Interactive clinical cases",
    "osce": "OSCE preparation & AI patient",
    "flashcards": "Flashcards with spaced repetition",
    "study_plan": "Study plans",
    "progress": "Progress analytics",
    "voice": "Voice input & read-aloud",
    "personalization": "Advanced personalization",
    "challenge": "Weekly challenge",
    "notebook": "Mistake notebook",
    "fsp": "Doctor-language conversations (German, Russian)",
    "groups": "Study groups",
    "daily": "Case of the day",
    "referral": "Invite a friend",
}

# daily quotas per plan; None = unlimited
QUOTAS: dict[str, dict[str, int | None]] = {
    # Deliberately modest: one answer costs a real model call, and the platform also has a shared daily budget (GLOBAL_DAILY_LLM_CALLS).
    # Raise them only once the measured cost per active learner is known.
    "FREE": {"chat": 10, "research": 0, "ai_generate": 0},
    "PRO": {"chat": 60, "research": 10, "ai_generate": 0},
    "PREMIUM": {"chat": 150, "research": 30, "ai_generate": 20},
}


def new_user_subscription(user_id: str) -> Subscription:
    """The subscription row of a brand-new account: a time-limited trial of every feature during the open beta, otherwise FREE."""
    plan, days = settings.NEW_USER_TRIAL_PLAN.upper(), settings.NEW_USER_TRIAL_DAYS
    if days > 0 and plan in PLAN_RANK and plan != "FREE":
        now = utcnow()
        return Subscription(user_id=user_id, plan=plan, status="active", source="trial", started_at=now, expires_at=now + timedelta(days=days))
    return Subscription(user_id=user_id, plan="FREE", status="active", source="default")


def user_plan(db: Session, user: User) -> str:
    if user.role == "admin":
        return "PREMIUM"
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if not sub or not has_access(sub):
        return "FREE"
    return sub.plan if sub.plan in PLAN_RANK else "FREE"


def has_access(sub: Subscription, now=None) -> bool:  # noqa: ANN001
    """Does this subscription row currently grant its plan? Active and not past `expires_at` (None = no expiry)."""
    now = now or utcnow()
    if sub.status != "active":
        return False
    return not (sub.expires_at and sub.expires_at < now)


def billing_summary(db: Session, user: User) -> dict:
    """Subscription state shown on the subscription page."""
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if not sub:
        return {"status": "none", "plan": "FREE", "source": "default", "expires_at": None, "started_at": None}
    return {"status": sub.status, "plan": user_plan(db, user), "source": sub.source, "expires_at": sub.expires_at, "started_at": sub.started_at}


def user_features(db: Session, user: User) -> set[str]:
    plan = user_plan(db, user)
    feats = {f for f, mp in FEATURE_MIN_PLAN.items() if PLAN_RANK[plan] >= PLAN_RANK[mp]}
    now = utcnow()
    for e in db.scalars(select(Entitlement).where(Entitlement.user_id == user.id)):
        if e.expires_at and e.expires_at < now:
            continue
        (feats.add if e.granted else feats.discard)(e.feature)
    return feats


def has_feature(db: Session, user: User, feature: str) -> bool:
    return feature in user_features(db, user)


def require_feature(db: Session, user: User, feature: str) -> None:
    if not has_feature(db, user, feature):
        needed = FEATURE_MIN_PLAN.get(feature, "PREMIUM")
        raise HTTPException(
            status_code=403,
            detail={"code": "upgrade_required", "feature": feature, "required_plan": needed, "message": f"'{FEATURE_LABELS.get(feature, feature)}' requires the {needed} plan."},
        )


def usage_day() -> date:
    return utcnow().date()  # one clock for every instance and time zone


def usage_today(db: Session, user_id: str, kind: str) -> int:
    row = db.scalar(select(UsageCounter).where(UsageCounter.user_id == user_id, UsageCounter.day == usage_day(), UsageCounter.kind == kind))
    return row.count if row else 0


def consume_quota(db: Session, user: User, kind: str, amount: int = 1) -> None:
    """Increment today's counter or raise 429 when the plan's daily limit is reached."""
    if user.role == "admin":
        return
    limit = QUOTAS[user_plan(db, user)].get(kind)
    day = usage_day()
    denied = HTTPException(status_code=429, detail={"code": "quota_exceeded", "kind": kind, "limit": limit, "message": f"Daily limit of {limit} reached for '{kind}'. Upgrade your plan for more."})
    if limit is not None and amount > limit:
        raise denied
    where = [UsageCounter.user_id == user.id, UsageCounter.day == day, UsageCounter.kind == kind]
    for _ in range(3):
        # one atomic conditional UPDATE: concurrent requests can neither exceed the limit nor lose an increment
        stmt = update(UsageCounter).where(*where, *([UsageCounter.count + amount <= limit] if limit is not None else [])).values(count=UsageCounter.count + amount)
        if db.execute(stmt).rowcount:
            db.commit()
            return
        if db.scalar(select(UsageCounter.id).where(*where)):
            db.rollback()
            raise denied  # the row exists but the limit would be exceeded
        try:
            db.add(UsageCounter(user_id=user.id, day=day, kind=kind, count=amount))
            db.commit()
            return
        except IntegrityError:  # a concurrent request created today's row first: loop and increment it
            db.rollback()
    raise denied


def release_quota(db: Session, user: User, kind: str, amount: int = 1) -> None:
    """Give back quota that bought nothing (the model failed and no answer was produced): a learner must not lose a day's allowance to an outage."""
    if user.role == "admin" or amount <= 0:
        return
    db.execute(update(UsageCounter).where(UsageCounter.user_id == user.id, UsageCounter.day == usage_day(), UsageCounter.kind == kind, UsageCounter.count >= amount).values(count=UsageCounter.count - amount))
    db.commit()


def entitlement_summary(db: Session, user: User) -> dict:
    plan = user_plan(db, user)
    feats = user_features(db, user)
    return {
        "plan": plan,
        "features": sorted(feats),
        "planned": PLANNED_FEATURES,
        "quotas": {k: {"limit": v, "used": usage_today(db, user.id, k)} for k, v in QUOTAS[plan].items()} if user.role != "admin" else {},
    }
