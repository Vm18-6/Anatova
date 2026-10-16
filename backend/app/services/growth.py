"""Growth measurement for the administrator: who signed up, who did something, who came back, who asked for a paid plan, and which features are used.

Everything is computed from tables that already exist (attempts, daily answers, challenge entries, doctor conversations, flashcard reviews, subscription requests): no
tracking of pages, no new personal data. The numbers are counts of accounts, never a list of people.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.db.models import (
    CaseAttempt, ChallengeEntry, DailyAnswer, FlashcardReview, FspAttempt, ManualSubscriptionRequest, OSCEAttempt, QuestionAttempt, StudySession, Subscription, User,
)

MAX_COHORT = 50_000
# (label shown in the console, model, user column, time column): what counts as "did something"
ACTIVITY = [
    ("Question practice", QuestionAttempt, QuestionAttempt.user_id, QuestionAttempt.created_at),
    ("Case of the day", DailyAnswer, DailyAnswer.user_id, DailyAnswer.created_at),
    ("Weekly challenge", ChallengeEntry, ChallengeEntry.user_id, ChallengeEntry.started_at),
    ("Doctor conversations", FspAttempt, FspAttempt.user_id, FspAttempt.created_at),
    ("OSCE", OSCEAttempt, OSCEAttempt.user_id, OSCEAttempt.created_at),
    ("Clinical cases", CaseAttempt, CaseAttempt.user_id, CaseAttempt.created_at),
    ("Flashcards", FlashcardReview, FlashcardReview.user_id, FlashcardReview.reviewed_at),
    ("Study sessions", StudySession, StudySession.user_id, StudySession.started_at),
]
NOT_PAID_SOURCES = ("trial", "default", "referral")


def activity(db: Session, since: datetime, user_ids: set[str] | None = None) -> list[tuple[str, datetime, str]]:
    """(user id, time, feature) of every activity since `since`."""
    out: list[tuple[str, datetime, str]] = []
    for label, _model, ucol, tcol in ACTIVITY:
        stmt = select(ucol, tcol).where(tcol >= since)
        for uid, ts in db.execute(stmt):
            if ts is not None and (user_ids is None or uid in user_ids):
                out.append((uid, ts, label))
    return out


def _pct(n: int, d: int) -> float | None:
    return round(n / d, 3) if d else None


def report(db: Session, days: int = 30, now: datetime | None = None) -> dict:
    now = now or utcnow()
    since = now - timedelta(days=days)
    users = list(db.execute(select(User.id, User.created_at, User.email_verified, User.role).where(User.created_at >= since).limit(MAX_COHORT)))
    cohort = {uid: (created, bool(verified)) for uid, created, verified, role in users if role == "student"}
    ids = set(cohort)

    # activity of the cohort from the day each one signed up
    acts: dict[str, list[datetime]] = defaultdict(list)
    for uid, ts, _ in activity(db, since, ids):
        if ts >= cohort[uid][0]:
            acts[uid].append(ts)
    first = {u for u in ids if acts[u]}
    returned = {u for u in ids if any(t.date() > cohort[u][0].date() for t in acts[u])}
    eligible7 = {u for u in ids if cohort[u][0] <= now - timedelta(days=7)}
    d7 = {u for u in eligible7 if any(cohort[u][0] + timedelta(days=7) <= t < cohort[u][0] + timedelta(days=14) for t in acts[u])}
    asked = set(db.scalars(select(ManualSubscriptionRequest.user_id).where(ManualSubscriptionRequest.user_id.in_(ids)))) if ids else set()
    paid = set()
    if ids:
        for uid, plan, source, status, exp in db.execute(select(Subscription.user_id, Subscription.plan, Subscription.source, Subscription.status, Subscription.expires_at).where(Subscription.user_id.in_(ids))):
            if plan != "FREE" and status == "active" and source not in NOT_PAID_SOURCES and (exp is None or exp > now):
                paid.add(uid)
    funnel = [
        {"step": "Signed up", "users": len(ids), "rate": 1.0 if ids else None},
        {"step": "Confirmed the e-mail address", "users": sum(1 for u in ids if cohort[u][1]), "rate": _pct(sum(1 for u in ids if cohort[u][1]), len(ids))},
        {"step": "Did something (answered, played, reviewed)", "users": len(first), "rate": _pct(len(first), len(ids))},
        {"step": "Came back on another day", "users": len(returned), "rate": _pct(len(returned), len(ids))},
        {"step": "Active in days 7-14 (only those who signed up 7+ days ago)", "users": len(d7), "rate": _pct(len(d7), len(eligible7)), "of": len(eligible7)},
        {"step": "Asked for a paid plan", "users": len(asked), "rate": _pct(len(asked), len(ids))},
        {"step": "Has a paid plan now", "users": len(paid), "rate": _pct(len(paid), len(ids))},
    ]

    # use of the features by everyone, in the period, and the active users
    feat_users: dict[str, set[str]] = defaultdict(set)
    feat_events: dict[str, int] = defaultdict(int)
    by_day: dict[date, set[str]] = defaultdict(set)
    everyone = activity(db, since)
    for uid, ts, label in everyone:
        feat_users[label].add(uid)
        feat_events[label] += 1
        by_day[ts.date()].add(uid)
    today = now.date()
    def active(n: int) -> int:
        return len({u for d, s in by_day.items() if (today - d).days < n for u in s})
    features = sorted(({"feature": k, "users": len(v), "events": feat_events[k]} for k, v in feat_users.items()), key=lambda r: -r["users"])
    signups: dict[date, int] = defaultdict(int)
    for _, created, _, _ in users:
        signups[created.date()] += 1
    plans: dict[str, int] = defaultdict(int)
    for plan, status, exp in db.execute(select(Subscription.plan, Subscription.status, Subscription.expires_at)):
        plans[plan if status == "active" and (exp is None or exp > now) else "FREE"] += 1
    return {
        "days": days, "generated_at": now, "cohort": len(ids),
        "active": {"today": active(1), "week": active(7), "month": active(30)},
        "funnel": funnel, "features": features,
        "signups": [{"date": (today - timedelta(days=days - 1 - i)).isoformat(), "count": signups.get(today - timedelta(days=days - 1 - i), 0)} for i in range(days)],
        "plans": dict(plans),
    }
