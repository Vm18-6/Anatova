"""Invite a friend: the learner's code and link, who joined and what was earned (see app/services/referrals.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import feature_required
from app.db.models import Referral, User
from app.db.session import get_db
from app.services import referrals as svc

router = APIRouter(prefix="/referrals", tags=["referrals"])


@router.get("")
def mine(user: User = Depends(feature_required("referral")), db: Session = Depends(get_db)):
    svc.evaluate(db, user)
    code = svc.code_for(db, user)
    given = list(db.scalars(select(Referral).where(Referral.inviter_id == user.id)))
    rewarded = sum(1 for r in given if r.status == "rewarded")
    own = db.scalar(select(Referral).where(Referral.invitee_id == user.id))
    return {
        "code": code, "path": f"/register?ref={code}", "reward_days": svc.REWARD_DAYS, "min_answers": svc.MIN_ANSWERS,
        "invited": len(given), "rewarded": rewarded, "days_earned": min(rewarded, svc.MAX_REWARDS) * svc.REWARD_DAYS, "cap": svc.MAX_REWARDS, "cap_reached": rewarded >= svc.MAX_REWARDS,
        "invited_by_a_friend": own is not None,
        "my_status": ({"status": own.status, "answered": svc.answers(db, user.id), "needed": svc.MIN_ANSWERS} if own else None),
    }


class ClaimIn(BaseModel):
    code: str = Field(min_length=4, max_length=12)


@router.post("/claim")
def claim(body: ClaimIn, user: User = Depends(feature_required("referral")), db: Session = Depends(get_db)):
    """A new account says which friend's code it came with (the web app keeps the code from the link and sends it after the first sign-in)."""
    result = svc.claim(db, user, body.code)
    if result == "invalid":
        raise HTTPException(404, "This invitation code does not exist")
    return {"result": result}
