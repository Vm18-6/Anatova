"""Manual billing - the only way to buy a plan. A user requests PRO/PREMIUM, contacts the admin outside ANATOVA
(Telegram first, or WhatsApp/email; configured by MANUAL_BILLING_*), pays outside ANATOVA, and an admin verifies the
payment themselves and activates the plan by hand. ANATOVA never handles card or bank data.

`subscriptions` (see app/db/models.Subscription) remains the single source of truth for entitlements: activation here
writes to that same table through the same fields the admin's own `PUT /admin/users/{uid}/subscription` uses (plan,
status, source, started_at, expires_at), so entitlement checks, quota enforcement and expiration all keep working
unchanged (app/services/entitlements.has_access / user_plan). `ManualSubscriptionRequest` is only the request/review
trail around that one action; it never grants access by itself.
"""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import ManualSubscriptionRequest, Subscription, User
from app.services import fx
from app.services.entitlements import PAID as PAID_PLANS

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
    if settings.PUBLIC_PREVIEW_ONLY:
        return {"contacts": {}, "prices": {"PRO": None, "PREMIUM": None}, "preview_only": True}
    if settings.DAILY_FX_PRICING:
        return {"contacts": contact_options(), "prices": {"PRO": None, "PREMIUM": None}, "daily_fx": True, "quote": fx.quotes()}
    return {
        "contacts": contact_options(),
        "prices": {"PRO": settings.MANUAL_PRICE_PRO or None, "PREMIUM": settings.MANUAL_PRICE_PREMIUM or None},
    }


def my_active_requests(db: Session, user: User) -> list[ManualSubscriptionRequest]:
    return list(db.scalars(_active_requests_for(user).order_by(ManualSubscriptionRequest.created_at.desc(), ManualSubscriptionRequest.id.desc())))


def _active_requests_for(user: User):
    return select(ManualSubscriptionRequest).where(ManualSubscriptionRequest.user_id == user.id, ManualSubscriptionRequest.status.in_(ACTIVE_STATUSES))


def cancel_request(db: Session, user: User, *, plan: str | None) -> ManualSubscriptionRequest:
    stmt = _active_requests_for(user)
    if plan:
        stmt = stmt.where(ManualSubscriptionRequest.requested_plan == plan)
    req = db.scalar(stmt.order_by(ManualSubscriptionRequest.created_at.desc(), ManualSubscriptionRequest.id.desc()).limit(1).with_for_update())
    if not req:
        raise ManualBillingError("You have no open subscription request for this plan.", 404, "no_open_request")
    req.status = "cancelled"
    db.commit()
    return req


def _quote_of(req: ManualSubscriptionRequest) -> dict:
    return {"quote_currency": req.quote_currency, "quote_amount": req.quote_amount, "quote_rate_date": req.quote_rate_date}


def user_summary(req: ManualSubscriptionRequest) -> dict:
    """What a normal user may see about their own request: never admin_note, payment_reference or reviewed_by."""
    return {"id": req.id, "plan": req.requested_plan, "status": req.status, "contact_channel": req.contact_channel, "created_at": req.created_at, **_quote_of(req)}


def create_request(
    db: Session, user: User, *, plan: str, contact_channel: str, message: str,
    currency: str | None = None, amount: int | None = None, rate_date: str | None = None,
) -> ManualSubscriptionRequest:
    if settings.PUBLIC_PREVIEW_ONLY:
        raise ManualBillingError("New subscriptions are paused during the public preview.", 403, "preview_only")
    if plan not in PAID_PLANS:
        raise ManualBillingError("Choose PRO or PREMIUM.", 422, "invalid_plan")
    if contact_channel not in CONTACT_CHANNELS:
        raise ManualBillingError("Choose telegram, whatsapp or email.", 422, "invalid_contact_channel")
    if contact_channel not in contact_options():
        raise ManualBillingError("This contact channel is not available. Choose another way to contact us.", 422, "contact_unavailable")
    quoted: dict = {}
    if settings.DAILY_FX_PRICING:
        # The server's quote is the record; the learner must have seen exactly this amount.
        quote = fx.quotes()
        if not quote:
            raise ManualBillingError("Today's price is not available right now. Try again later.", 503, "quote_unavailable")
        if currency not in fx.CURRENCIES:
            raise ManualBillingError("Choose RUB or EGP.", 422, "invalid_currency")
        if amount != quote["plans"][plan][currency] or rate_date != quote["rate_date"]:
            raise ManualBillingError("The price was updated. Check the new amount and send the request again.", 409, "quote_changed")
        quoted = {"quote_currency": currency, "quote_amount": amount, "quote_rate_date": quote["rate_date"]}
    # Serialize submissions for one learner so two deliveries cannot create the same open request.
    db.execute(select(User.id).where(User.id == user.id).with_for_update()).scalar_one()
    dup = db.scalar(
        select(ManualSubscriptionRequest).where(
            ManualSubscriptionRequest.user_id == user.id, ManualSubscriptionRequest.requested_plan == plan, ManualSubscriptionRequest.status.in_(ACTIVE_STATUSES)
        )
    )
    if dup:
        raise ManualBillingError("You already have a pending request for this plan.", 409, "request_pending")
    req = ManualSubscriptionRequest(user_id=user.id, requested_plan=plan, status="pending", contact_channel=contact_channel, message=message[:500], **quoted)
    db.add(req)
    db.commit()
    return req


# ------------------------------------------------------------------------------ admin


def admin_detail(req: ManualSubscriptionRequest, user: User | None) -> dict:
    return {
        "id": req.id, "user_id": req.user_id, "email": user.email if user else None, "requested_plan": req.requested_plan, "status": req.status,
        "contact_channel": req.contact_channel, "message": req.message, "created_at": req.created_at, "reviewed_at": req.reviewed_at,
        "reviewed_by": req.reviewed_by, "admin_note": req.admin_note, "payment_reference": req.payment_reference,
        "activated_at": req.activated_at, "activated_plan": req.activated_plan, "expires_at": req.expires_at, **_quote_of(req),
    }


def set_status(db: Session, req: ManualSubscriptionRequest, *, admin: User, status: str, admin_note: str | None) -> ManualSubscriptionRequest:
    """Workflow-only transitions (Contacted / Payment pending / Cancelled). Approval only ever happens through activate(),
    rejection only through reject() - both keep their own dedicated audit trail with the fields that matter for each."""
    if status not in ("contacted", "payment_pending", "cancelled"):
        raise ManualBillingError("status must be one of: contacted, payment_pending, cancelled (use activate/reject for approval or rejection).", 422, "invalid_status")
    if req.status not in ACTIVE_STATUSES:
        raise ManualBillingError(f"Request is already {req.status}.", 409, "not_pending")
    # The admin endpoint commits this transition together with its audit row.
    req.status, req.reviewed_at, req.reviewed_by = status, utcnow(), admin.id
    if admin_note is not None:
        req.admin_note = admin_note[:500]
    return req


def activate(db: Session, req: ManualSubscriptionRequest, *, admin: User, plan: str, days: int, payment_reference: str | None, admin_note: str | None) -> Subscription:
    if plan not in PAID_PLANS:
        raise ManualBillingError("Choose PRO or PREMIUM.", 422, "invalid_plan")
    if req.status not in ACTIVE_STATUSES:
        raise ManualBillingError(f"Request is already {req.status} and cannot be activated again.", 409, "not_activatable")
    db.execute(select(User.id).where(User.id == req.user_id).with_for_update()).scalar_one()
    sub = db.scalar(select(Subscription).where(Subscription.user_id == req.user_id).with_for_update()) or Subscription(user_id=req.user_id)
    now = utcnow()
    expires = sub.expires_at
    if expires and expires.tzinfo is None:  # SQLite fixtures store naive UTC; PostgreSQL stores aware values.
        expires = expires.replace(tzinfo=now.tzinfo)
    renewal = sub.plan == plan and sub.status == "active" and expires is not None and expires > now
    if not renewal:
        sub.started_at = now
    sub.plan, sub.status, sub.source = plan, "active", "admin_manual"
    sub.expires_at = (expires if renewal else now) + timedelta(days=days)
    db.add(sub)
    req.status, req.reviewed_at, req.reviewed_by = "approved", now, admin.id
    req.activated_at, req.activated_plan, req.expires_at = now, plan, sub.expires_at
    if payment_reference is not None:
        req.payment_reference = payment_reference[:120]
    if admin_note is not None:
        req.admin_note = admin_note[:500]
    return sub


def reject(db: Session, req: ManualSubscriptionRequest, *, admin: User, admin_note: str | None) -> ManualSubscriptionRequest:
    if req.status not in ACTIVE_STATUSES:
        raise ManualBillingError(f"Request is already {req.status}.", 409, "not_pending")
    req.status, req.reviewed_at, req.reviewed_by = "rejected", utcnow(), admin.id
    if admin_note is not None:
        req.admin_note = admin_note[:500]
    return req


__all__ = [
    "ManualBillingError", "ACTIVE_STATUSES", "ALL_STATUSES", "CONTACT_CHANNELS", "contact_options", "config_for_user",
    "my_active_requests", "cancel_request", "user_summary", "create_request", "admin_detail", "set_status", "activate", "reject",
]
