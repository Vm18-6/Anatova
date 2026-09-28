from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import audit, get_current_user
from app.db.models import User
from app.db.session import get_db
from app.payments import PROVIDERS, BillingError, get_provider
from app.payments import service as billing
from app.payments.base import WebhookError
from app.services import manual_billing

router = APIRouter(prefix="/billing", tags=["billing"])
logger = logging.getLogger("anatova.billing")
MAX_WEBHOOK_BYTES = 1_000_000


class PlanIn(BaseModel):
    plan: str = Field(pattern="^(PRO|PREMIUM)$")


class CancelIn(BaseModel):
    at_period_end: bool = True


class ManualRequestIn(BaseModel):
    plan: str = Field(pattern="^(PRO|PREMIUM)$")
    preferred_contact: str = Field(pattern="^(telegram|whatsapp|email)$")
    message: str = Field(default="", max_length=500)


def _manual_http(e: manual_billing.ManualBillingError) -> HTTPException:
    return HTTPException(e.status_code, detail={"code": e.code, "message": str(e)})


def _http(e: BillingError) -> HTTPException:
    return HTTPException(e.status_code, detail={"code": e.code, "message": str(e)})


@router.get("/config")
def config(user: User = Depends(get_current_user)):
    """What the billing page needs: which processor is active and whether it is in test mode. Never returns keys."""
    name = settings.payment_provider_name
    prov = PROVIDERS.get(name)
    return {
        "provider": name or None, "enabled": bool(prov and prov.configured()), "mode": prov.mode() if prov else "unconfigured",
        "webhook_ready": bool(prov and prov.webhook_configured()), "simulated": settings.PAYMENTS_MODE == "simulated" and not name and not settings.is_production,
    }


@router.post("/checkout")
def checkout(body: PlanIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return billing.start_checkout(db, user, body.plan)
    except BillingError as e:
        raise _http(e) from e


@router.post("/change-plan")
def change_plan(body: PlanIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return billing.change_plan(db, user, body.plan)
    except BillingError as e:
        raise _http(e) from e


@router.post("/cancel")
def cancel(body: CancelIn | None = None, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return billing.cancel(db, user, (body or CancelIn()).at_period_end)
    except BillingError as e:
        raise _http(e) from e


@router.post("/resume")
def resume(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return billing.resume(db, user)
    except BillingError as e:
        raise _http(e) from e


@router.post("/portal")
def portal(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return billing.portal(db, user)
    except BillingError as e:
        raise _http(e) from e


@router.post("/manual/request", status_code=201)
def manual_request(body: ManualRequestIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Manual subscription MVP - see app/services/manual_billing.py. Independent of PAYMENT_PROVIDER; the target user is
    always the authenticated caller, never client-supplied."""
    try:
        req = manual_billing.create_request(db, user, plan=body.plan, contact_channel=body.preferred_contact, message=body.message)
    except manual_billing.ManualBillingError as e:
        raise _manual_http(e) from e
    return manual_billing.user_summary(req)


async def _handle_webhook(provider: str, notification: str | None, request: Request, db: Session):
    """Shared by both webhook routes below. Unauthenticated by design (the provider cannot log in) but every request must carry a valid signature."""
    if provider not in PROVIDERS:
        raise HTTPException(404, "Unknown provider")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Payload too large")
    payload = await request.body()
    if len(payload) > MAX_WEBHOOK_BYTES:
        raise HTTPException(413, "Payload too large")
    try:
        result = await run_in_threadpool(billing.process_webhook, db, provider, payload, dict(request.headers), None, notification)
    except WebhookError as e:
        logger.warning("rejected %s webhook: %s", provider, e)
        audit(db, request, None, "billing.webhook_rejected", "webhook", provider, reason=str(e)[:120])
        raise HTTPException(400, "Invalid webhook signature") from None
    except BillingError as e:
        logger.error("%s webhook could not be processed: %s", provider, e)
        raise HTTPException(e.status_code, "Webhook could not be processed") from None
    return get_provider(provider).webhook_ack(result)


@router.post("/webhook/{provider}", include_in_schema=True)
async def webhook(provider: str, request: Request, db: Session = Depends(get_db)):
    """Single webhook URL: Stripe/Paddle put the event kind inside the (signed) body itself."""
    return await _handle_webhook(provider, None, request, db)


@router.post("/webhook/{provider}/{notification}", include_in_schema=True)
async def webhook_typed(provider: str, notification: str, request: Request, db: Session = Depends(get_db)):
    """Per-notification-type webhook URL, e.g. /webhook/cloudpayments/Pay - CloudPayments configures one URL per
    notification type in its Back Office instead of putting the kind inside the body (see PaymentProvider.verify_webhook)."""
    return await _handle_webhook(provider, notification, request, db)


__all__ = ["router", "get_provider"]
