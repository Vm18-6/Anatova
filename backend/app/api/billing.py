"""Billing is manual only: the user asks for a plan here, pays the admin outside ANATOVA (Telegram first), and an admin
activates the plan (see app/services/manual_billing.py and the /admin/billing/manual-requests endpoints)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.models import User
from app.db.session import get_db
from app.services import manual_billing

router = APIRouter(prefix="/billing", tags=["billing"])


class ManualRequestIn(BaseModel):
    plan: str = Field(pattern="^(PRO|PREMIUM)$")
    preferred_contact: str = Field(pattern="^(telegram|whatsapp|email)$")
    message: str = Field(default="", max_length=500)
    currency: str | None = Field(default=None, pattern="^(RUB|EGP)$")
    amount: int | None = Field(default=None, ge=1)
    rate_date: str | None = Field(default=None, max_length=10)


def _manual_http(e: manual_billing.ManualBillingError) -> HTTPException:
    return HTTPException(e.status_code, detail={"code": e.code, "message": str(e)})


@router.get("/config")
def config(user: User = Depends(get_current_user)):
    """Contact channels and display prices for the subscription page."""
    return manual_billing.config_for_user()


@router.post("/manual/request", status_code=201)
def manual_request(body: ManualRequestIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """The target user is always the authenticated caller, never client-supplied."""
    try:
        req = manual_billing.create_request(db, user, plan=body.plan, contact_channel=body.preferred_contact, message=body.message,
                                            currency=body.currency, amount=body.amount, rate_date=body.rate_date)
    except manual_billing.ManualBillingError as e:
        raise _manual_http(e) from e
    return manual_billing.user_summary(req)


@router.post("/manual/request/cancel")
def manual_request_cancel(
    plan: str | None = Query(default=None, pattern="^(PRO|PREMIUM)$"), user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Withdraw the caller's open request for that plan. Legacy callers omit it to withdraw the latest."""
    try:
        return manual_billing.user_summary(manual_billing.cancel_request(db, user, plan=plan))
    except manual_billing.ManualBillingError as e:
        raise _manual_http(e) from e


__all__ = ["router"]
