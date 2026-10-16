"""Invite a friend: a learner shares a link with a code; when the friend has really started, both get a week of PRO.

"Really started" is hard to fake cheaply: the friend confirmed the e-mail address (when the platform asks for it) and answered at least `MIN_ANSWERS` questions. An inviter earns the
week for at most `MAX_REWARDS` friends; a friend earns it once. The reward is a PRO subscription row with source "referral" (not counted as a paid plan in the growth numbers),
or, for someone who already has access, more days on the end date. Nothing here touches money.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import QuestionAttempt, Referral, ReferralCode, Subscription, User
from app.services import entitlements as ent

REWARD_DAYS = 7
MIN_ANSWERS = 10
MAX_REWARDS = 10  # friends an inviter is rewarded for
CLAIM_WINDOW_DAYS = 3  # a code can be claimed by an account at most this old
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def code_for(db: Session, user: User) -> str:
    row = db.get(ReferralCode, user.id)
    if row:
        return row.code
    for _ in range(10):
        c = "".join(secrets.choice(ALPHABET) for _ in range(6))
        if not db.scalar(select(ReferralCode.user_id).where(ReferralCode.code == c)):
            db.add(ReferralCode(user_id=user.id, code=c))
            db.commit()
            return c
    raise RuntimeError("could not make a referral code")


def claim(db: Session, invitee: User, code: str) -> str:
    """Attach the invitee to the owner of `code`. Returns "ok", "invalid", "own", "already" or "too_old"."""
    owner = db.scalar(select(ReferralCode).where(ReferralCode.code == code.strip().upper()))
    if not owner:
        return "invalid"
    if owner.user_id == invitee.id:
        return "own"
    if db.scalar(select(Referral.id).where(Referral.invitee_id == invitee.id)):
        return "already"
    if invitee.created_at < utcnow() - timedelta(days=CLAIM_WINDOW_DAYS):
        return "too_old"
    db.add(Referral(inviter_id=owner.user_id, invitee_id=invitee.id))
    db.commit()
    return "ok"


def answers(db: Session, user_id: str) -> int:
    return int(db.scalar(select(func.count()).select_from(QuestionAttempt).where(QuestionAttempt.user_id == user_id)) or 0)


def qualifies(db: Session, invitee: User) -> bool:
    verified = invitee.email_verified or not settings.REQUIRE_EMAIL_VERIFICATION
    return bool(invitee.is_active and verified and answers(db, invitee.id) >= MIN_ANSWERS)


def grant_days(db: Session, user: User, days: int = REWARD_DAYS) -> None:
    """A week of PRO: a new row for someone on the free plan, more days on the end date for someone who already has access (never shortens)."""
    now = utcnow()
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if sub is None:
        db.add(Subscription(user_id=user.id, plan="PRO", status="active", source="referral", started_at=now, expires_at=now + timedelta(days=days)))
    elif ent.has_access(sub) and sub.plan != "FREE":
        if sub.expires_at is not None:
            sub.expires_at = sub.expires_at + timedelta(days=days)
    else:
        sub.plan, sub.status, sub.source, sub.started_at, sub.expires_at = "PRO", "active", "referral", now, now + timedelta(days=days)


def rewarded_count(db: Session, inviter_id: str) -> int:
    return int(db.scalar(select(func.count()).select_from(Referral).where(Referral.inviter_id == inviter_id, Referral.status == "rewarded")) or 0)


def evaluate(db: Session, user: User) -> int:
    """Reward the pending referrals of `user` (as inviter or as invitee) that now qualify. Returns how many were rewarded."""
    pending = list(db.scalars(select(Referral).where(Referral.status == "pending", (Referral.inviter_id == user.id) | (Referral.invitee_id == user.id))))
    n = 0
    for r in pending:
        invitee = db.get(User, r.invitee_id)
        inviter = db.get(User, r.inviter_id)
        if not invitee or not inviter or not qualifies(db, invitee):
            continue
        r.status, r.rewarded_at = "rewarded", utcnow()
        grant_days(db, invitee)
        if rewarded_count(db, inviter.id) < MAX_REWARDS:  # this one is already marked above: the count includes it
            grant_days(db, inviter)
        n += 1
    if n:
        db.commit()
    return n
