"""Manual subscription MVP: a user requests PRO/PREMIUM, contacts the admin outside ANATOVA (Telegram/WhatsApp/email,
configured by MANUAL_BILLING_*), pays outside ANATOVA, and an admin verifies the payment themselves and activates the
plan by hand. This is independent of PAYMENT_PROVIDER/StripeProvider/PaddleProvider/CloudPaymentsProvider - none of those
are touched by anything here - and works even when no automated provider is configured.

`subscriptions` (see app/db/models.Subscription) remains the single source of truth for entitlements: activation here
writes to that same table through the same fields Stripe/Paddle/CloudPayments webhooks and the admin's own manual
`PUT /admin/users/{uid}/subscription` already use (plan, status, source, started_at, expires_at), so entitlement checks,
quota enforcement and expiration all keep working unchanged (app/services/entitlements.has_access / user_plan).
`ManualSubscriptionRequest` is only the request/review trail around that one action; it never grants access by itself.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import ManualSubscriptionRequest, Subscription, User
from app.payments.base import PAID_PLANS

ACTIVE_STATUSES = ("pending", "contacted", "payment_pending")
ALL_STATUSES = ("pending", "contacted", "payment_pending", "approved", "rejected", "cancelled")
CONTACT_CHANNELS = ("telegram", "whatsapp", "email")


class ManualBillingError(Exception):
    def __init__(self, message: str, status_code: int = 400, code: str = "manual_billing_error") -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def contact_options() -> dict:
    """Only the channel NAMES the admin configured are ever considered "available"; empty ones are omitted, not shown broken."""
    opts = {}
    if settings.MANUAL_BILLING_TELEGRAM_URL:
        opts["telegram"] = settings.MANUAL_BILLING_TELEGRAM_URL
    if settings.MANUAL_BILLING_WHATSAPP_URL:
        opts["whatsapp"] = settings.MANUAL_BILLING_WHATSAPP_URL
    if settings.MANUAL_BILLING_EMAIL:
        opts["email"] = settings.MANUAL_BILLING_EMAIL
    return opts


def config_for_user() -> dict:
    return {
        "contacts": contact_options(),
        "prices_rub": {"PRO": settings.MANUAL_PRICE_PRO_RUB or None, "PREMIUM": settings.MANUAL_PRICE_PREMIUM_RUB or None},
    }


def my_active_request(db: Session, user: User) -> ManualSubscriptionRequest | None:
    return db.scalar(
        select(ManualSubscriptionRequest)
        .where(ManualSubscriptionRequest.user_id == user.id, ManualSubscriptionRequest.status.in_(ACTIVE_STATUSES))
        .order_by(ManualSubscriptionRequest.created_at.desc())
    )


def user_summary(req: ManualSubscriptionRequest) -> dict:
    """What a normal user may see about their own request: never admin_note, payment_reference or reviewed_by."""
    return {"id": req.id, "plan": req.requested_plan, "status": req.status, "contact_channel": req.contact_channel, "created_at": req.created_at}


def create_request(db: Session, user: User, *, plan: str, contact_channel: str, message: str) -> ManualSubscriptionRequest:
    if plan not in PAID_PLANS:
        raise ManualBillingError("Choose PRO or PREMIUM.", 422, "invalid_plan")
    if contact_channel not in CONTACT_CHANNELS:
        raise ManualBillingError("Choose telegram, whatsapp or email.", 422, "invalid_contact_channel")
    dup = db.scalar(
        select(ManualSubscriptionRequest).where(
            ManualSubscriptionRequest.user_id == user.id, ManualSubscriptionRequest.requested_plan == plan, ManualSubscriptionRequest.status.in_(ACTIVE_STATUSES)
        )
    )
    if dup:
        raise ManualBillingError("You already have a pending request for this plan.", 409, "request_pending")
    req = ManualSubscriptionRequest(user_id=user.id, requested_plan=plan, status="pending", contact_channel=contact_channel, message=message[:500])
    db.add(req)
    db.commit()
    return req


# ------------------------------------------------------------------------------ admin


def admin_detail(req: ManualSubscriptionRequest, user: User | None) -> dict:
    return {
        "id": req.id, "user_id": req.user_id, "email": user.email if user else None, "requested_plan": req.requested_plan, "status": req.status,
        "contact_channel": req.contact_channel, "message": req.message, "created_at": req.created_at, "reviewed_at": req.reviewed_at,
        "reviewed_by": req.reviewed_by, "admin_note": req.admin_note, "payment_reference": req.payment_reference,
        "activated_at": req.activated_at, "activated_plan": req.activated_plan, "expires_at": req.expires_at,
    }


def set_status(db: Session, req: ManualSubscriptionRequest, *, admin: User, status: str, admin_note: str | None) -> ManualSubscriptionRequest:
    """Workflow-only transitions (Contacted / Payment pending / Cancelled). Approval only ever happens through activate(),
    rejection only through reject() - both keep their own dedicated audit trail with the fields that matter for each."""
    if status not in ("contacted", "payment_pending", "cancelled"):
        raise ManualBillingError("status must be one of: contacted, payment_pending, cancelled (use activate/reject for approval or rejection).", 422, "invalid_status")
    if req.status not in ACTIVE_STATUSES:
        raise ManualBillingError(f"Request is already {req.status}.", 409, "not_pending")
    req.status, req.reviewed_at, req.reviewed_by = status, utcnow(), admin.id
    if admin_note is not None:
        req.admin_note = admin_note[:500]
    db.commit()
    return req


def activate(db: Session, req: ManualSubscriptionRequest, *, admin: User, plan: str, days: int, payment_reference: str | None, admin_note: str | None) -> Subscription:
    if plan not in PAID_PLANS:
        raise ManualBillingError("Choose PRO or PREMIUM.", 422, "invalid_plan")
    if req.status in ("rejected", "cancelled"):
        raise ManualBillingError(f"Request is {req.status} and cannot be activated; change its status first.", 409, "not_activatable")
    sub = db.scalar(select(Subscription).where(Subscription.user_id == req.user_id)) or Subscription(user_id=req.user_id)
    sub.plan, sub.status, sub.source, sub.started_at = plan, "active", "admin_manual", utcnow()
    sub.expires_at = utcnow() + timedelta(days=days) if days else None
    db.add(sub)
    req.status, req.reviewed_at, req.reviewed_by = "approved", utcnow(), admin.id
    req.activated_at, req.activated_plan, req.expires_at = utcnow(), plan, sub.expires_at
    if payment_reference is not None:
        req.payment_reference = payment_reference[:120]
    if admin_note is not None:
        req.admin_note = admin_note[:500]
    db.commit()
    return sub


def reject(db: Session, req: ManualSubscriptionRequest, *, admin: User, admin_note: str | None) -> ManualSubscriptionRequest:
    if req.status not in ACTIVE_STATUSES:
        raise ManualBillingError(f"Request is already {req.status}.", 409, "not_pending")
    req.status, req.reviewed_at, req.reviewed_by = "rejected", utcnow(), admin.id
    if admin_note is not None:
        req.admin_note = admin_note[:500]
    db.commit()
    return req


__all__ = [
    "ManualBillingError", "ACTIVE_STATUSES", "ALL_STATUSES", "CONTACT_CHANNELS", "contact_options", "config_for_user",
    "my_active_request", "user_summary", "create_request", "admin_detail", "set_status", "activate", "reject",
]
