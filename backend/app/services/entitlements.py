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
FEATURE_MIN_PLAN: dict[str, str] = {
    # FREE
    "chat": "FREE",
    "chat_history": "FREE",
    "language": "FREE",
    # PRO
    "exams": "PRO",
    "sources": "PRO",
    "search": "PRO",
    "research": "PRO",
    "question_bank": "PRO",
    "live_literature": "PRO",
    # PREMIUM
    "advanced_ai": "PREMIUM",
    "mcq": "PREMIUM",
    "mcq_generate": "PREMIUM",
    "cases": "PREMIUM",
    "osce": "PREMIUM",
    "flashcards": "PREMIUM",
    "study_plan": "PREMIUM",
    "progress": "PREMIUM",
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
    "mcq_generate": "AI-generated validated MCQs",
    "cases": "Interactive clinical cases",
    "osce": "OSCE preparation & AI patient",
    "flashcards": "Flashcards with spaced repetition",
    "study_plan": "Study plans",
    "progress": "Progress analytics",
    "voice": "Voice input & read-aloud",
    "personalization": "Advanced personalization",
}

# daily quotas per plan; None = unlimited
QUOTAS: dict[str, dict[str, int | None]] = {
    "FREE": {"chat": 15, "research": 0, "ai_generate": 0},
    "PRO": {"chat": 100, "research": 20, "ai_generate": 0},
    "PREMIUM": {"chat": 500, "research": 80, "ai_generate": 60},
}


def user_plan(db: Session, user: User) -> str:
    if user.role == "admin":
        return "PREMIUM"
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if not sub or not has_access(sub):
        return "FREE"
    return sub.plan if sub.plan in PLAN_RANK else "FREE"


def has_access(sub: Subscription, now=None) -> bool:  # noqa: ANN001
    """Does this subscription row currently grant its plan? The rules live in one place so every code path agrees.

    * admin / simulated grants: status active and not past `expires_at`;
    * provider subscriptions: active or trialing until the paid period ends (plus a small slack for a delayed renewal webhook);
      past_due keeps access only during the grace window; canceled (incl. cancel-at-period-end once the period has ended), unpaid,
      paused, incomplete, expired and refunded grant nothing.
    """
    now = now or utcnow()
    if sub.status not in ("active", "trialing", "past_due"):
        return False
    if sub.provider:
        if sub.status == "past_due":
            return bool(sub.grace_until and now < sub.grace_until)
        end = sub.current_period_end
        return not (end and now > end + timedelta(days=settings.BILLING_PERIOD_SLACK_DAYS))
    if sub.status == "past_due":
        return False
    return not (sub.expires_at and sub.expires_at < now)


def billing_summary(db: Session, user: User) -> dict:
    """Subscription state shown on the billing page (never contains provider secrets or card data)."""
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if not sub:
        return {"status": "none", "plan": "FREE", "provider": None, "renews_at": None, "cancel_at_period_end": False, "grace_until": None, "manageable": False}
    from app.payments import PROVIDERS  # local import: avoids a hard dependency of every entitlements caller on the payments package

    prov = PROVIDERS.get(sub.provider or "")
    return {
        "status": sub.status, "plan": user_plan(db, user), "provider": sub.provider, "source": sub.source,
        "renews_at": sub.current_period_end if sub.provider else sub.expires_at, "current_period_start": sub.current_period_start,
        "cancel_at_period_end": bool(sub.cancel_at_period_end), "canceled_at": sub.canceled_at, "grace_until": sub.grace_until if sub.status == "past_due" else None,
        # A provider without a self-service billing portal (e.g. CloudPayments: create_portal() has nothing to call) never
        # reports "manageable", so the frontend does not offer a "manage billing" button that would only error when clicked.
        "manageable": bool(sub.provider and sub.provider_customer_id and prov and prov.supports_portal), "started_at": sub.started_at,
    }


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


def entitlement_summary(db: Session, user: User) -> dict:
    plan = user_plan(db, user)
    feats = user_features(db, user)
    return {
        "plan": plan,
        "features": sorted(feats),
        "planned": PLANNED_FEATURES,
        "quotas": {k: {"limit": v, "used": usage_today(db, user.id, k)} for k, v in QUOTAS[plan].items()} if user.role != "admin" else {},
    }
