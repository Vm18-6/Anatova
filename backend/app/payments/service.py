"""Billing orchestration: checkout, plan changes, cancellation, and the webhook state machine that drives entitlements.

The provider's webhook is the only source of truth for what a user has paid for. Redirecting back from checkout proves nothing;
the Subscription row (and therefore the user's entitlements) changes only inside `process_webhook`, after signature verification,
in one database transaction together with the idempotency record of the event.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import AuditLog, PaymentCustomer, PaymentEvent, Profile, Subscription, User
from app.payments import get_provider
from app.payments.base import PAID_PLANS, BillingError, NormalizedEvent, PaymentProvider, WebhookError
from app.services import entitlements as ent

logger = logging.getLogger("anatova.billing")

_TERMINAL = {"canceled", "expired", "unpaid", "paused", "incomplete", "refunded"}
MAX_UNRESOLVED_ATTEMPTS = 5


# ------------------------------------------------------------------------------ checkout and self-service


def _return_url(path: str) -> str:
    base = settings.frontend_url
    if not base:
        raise BillingError("FRONTEND_URL is not configured.", 503, "billing_not_configured")
    if settings.is_production and not base.startswith("https://"):
        raise BillingError("FRONTEND_URL must use https in production.", 503, "billing_not_configured")
    return f"{base}{path}"


def _customer(db: Session, provider: PaymentProvider, user: User) -> str:
    row = db.scalar(select(PaymentCustomer).where(PaymentCustomer.user_id == user.id, PaymentCustomer.provider == provider.name))
    if row:
        return row.provider_customer_id
    profile = db.get(Profile, user.id)
    cid = provider.create_customer(user_id=user.id, email=user.email, name=profile.full_name if profile else "")
    db.add(PaymentCustomer(user_id=user.id, provider=provider.name, provider_customer_id=cid, email=user.email))
    db.commit()
    return cid


def _own_subscription(db: Session, user: User, provider: PaymentProvider) -> Subscription:
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if not sub or sub.provider != provider.name or not sub.provider_subscription_id:
        raise BillingError("There is no active paid subscription to manage.", 409, "no_subscription")
    return sub


def start_checkout(db: Session, user: User, plan: str) -> dict:
    provider = get_provider()
    if plan not in PAID_PLANS:
        raise BillingError("Choose PRO or PREMIUM.", 422, "invalid_plan")
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    if sub and sub.provider == provider.name and sub.provider_subscription_id:
        if sub.status == "past_due":
            raise BillingError("Your last payment failed. Update your payment method in the billing portal.", 409, "payment_issue")
        if ent.has_access(sub):
            raise BillingError("You already have an active subscription. Use 'change plan' or the billing portal.", 409, "already_subscribed")
    customer = _customer(db, provider, user)
    session = provider.create_checkout(user_id=user.id, customer_id=customer, plan=plan, success_url=_return_url("/subscription?checkout=success"), cancel_url=_return_url("/subscription?checkout=cancelled"))
    _audit(db, user.id, "billing.checkout_created", sub.id if sub else "", provider=provider.name, plan=plan, session=session.id)
    db.commit()
    return {"url": session.url, "provider": provider.name, "mode": provider.mode(), "plan": plan}


def change_plan(db: Session, user: User, plan: str) -> dict:
    provider = get_provider()
    if plan not in PAID_PLANS:
        raise BillingError("Choose PRO or PREMIUM.", 422, "invalid_plan")
    sub = _own_subscription(db, user, provider)
    if not ent.has_access(sub):
        raise BillingError("This subscription is not active. Start a new checkout instead.", 409, "not_active")
    if sub.plan == plan:
        raise BillingError("You are already on this plan.", 409, "same_plan")
    upgrade = ent.PLAN_RANK[plan] > ent.PLAN_RANK.get(sub.plan, 0)
    old_plan = sub.plan
    provider.change_plan(subscription_id=sub.provider_subscription_id, plan=plan, upgrade=upgrade)
    if provider.confirms_plan_change_synchronously:
        # This provider (CloudPayments) does not push a separate asynchronous notification for a bare amount change; the
        # authenticated HTTPS response we just received from change_plan() IS the confirmation (see PaymentProvider.confirms_plan_change_synchronously).
        sub.plan, sub.price_id = plan, provider.price_id(plan)
        _audit(db, user.id, "billing.plan_change_applied", sub.id, provider=provider.name, old=old_plan, new=plan)
        db.commit()
        return {"requested": plan, "pending_confirmation": False}
    _audit(db, user.id, "billing.plan_change_requested", sub.id, provider=provider.name, old=old_plan, new=plan)
    db.commit()
    # The plan itself changes only when the provider confirms with a webhook.
    return {"requested": plan, "pending_confirmation": True}


def cancel(db: Session, user: User, at_period_end: bool = True) -> dict:
    provider = get_provider()
    sub = _own_subscription(db, user, provider)
    provider.cancel(subscription_id=sub.provider_subscription_id, at_period_end=at_period_end)
    _audit(db, user.id, "billing.cancel_requested", sub.id, provider=provider.name, at_period_end=at_period_end)
    db.commit()
    return {"requested": True, "at_period_end": at_period_end, "pending_confirmation": True}


def resume(db: Session, user: User) -> dict:
    provider = get_provider()
    sub = _own_subscription(db, user, provider)
    provider.resume(subscription_id=sub.provider_subscription_id)
    _audit(db, user.id, "billing.resume_requested", sub.id, provider=provider.name)
    db.commit()
    return {"requested": True, "pending_confirmation": True}


def portal(db: Session, user: User) -> dict:
    provider = get_provider()
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user.id))
    cust = db.scalar(select(PaymentCustomer).where(PaymentCustomer.user_id == user.id, PaymentCustomer.provider == provider.name))
    if not cust:
        raise BillingError("You have no billing account yet.", 409, "no_customer")
    url = provider.create_portal(customer_id=cust.provider_customer_id, return_url=_return_url("/subscription"), subscription_id=sub.provider_subscription_id if sub and sub.provider == provider.name else None)
    if not url:
        raise BillingError("The provider did not return a portal link.", 502)
    return {"url": url}


# ------------------------------------------------------------------------------ webhooks


def _audit(db: Session, user_id: str | None, action: str, entity_id: str = "", **meta) -> None:
    """Audit row added to the caller's transaction (commits with it, rolls back with it)."""
    db.add(AuditLog(user_id=user_id, action=action, entity="subscription", entity_id=str(entity_id), ip="", user_agent="payment-webhook" if action.startswith("billing.webhook") else "", meta=meta))


def _resolve_user(db: Session, ev: NormalizedEvent) -> str | None:
    if ev.user_id and db.get(User, ev.user_id):
        return ev.user_id
    if ev.subscription_id:
        s = db.scalar(select(Subscription).where(Subscription.provider == ev.provider, Subscription.provider_subscription_id == ev.subscription_id))
        if s:
            return s.user_id
    if ev.customer_id:
        c = db.scalar(select(PaymentCustomer).where(PaymentCustomer.provider == ev.provider, PaymentCustomer.provider_customer_id == ev.customer_id))
        if c:
            return c.user_id
        s = db.scalar(select(Subscription).where(Subscription.provider == ev.provider, Subscription.provider_customer_id == ev.customer_id))
        if s:
            return s.user_id
    return None


def _link_customer(db: Session, ev: NormalizedEvent, user_id: str) -> None:
    if not ev.customer_id:
        return
    existing = db.scalar(select(PaymentCustomer).where(PaymentCustomer.provider == ev.provider, PaymentCustomer.provider_customer_id == ev.customer_id))
    if existing:
        if existing.user_id != user_id:
            raise BillingError("Customer is already linked to another user.", 409, "customer_conflict")
        return
    if not db.scalar(select(PaymentCustomer).where(PaymentCustomer.user_id == user_id, PaymentCustomer.provider == ev.provider)):
        db.add(PaymentCustomer(user_id=user_id, provider=ev.provider, provider_customer_id=ev.customer_id, email=ev.email))


def _apply_subscription(db: Session, ev: NormalizedEvent, user_id: str) -> tuple[Subscription, str]:
    sub = db.scalar(select(Subscription).where(Subscription.user_id == user_id))
    if not sub:
        sub = Subscription(user_id=user_id, plan="FREE", status="incomplete", source=ev.provider, started_at=ev.created_at)
        db.add(sub)
    new_sub_id = ev.subscription_id
    if sub.provider == ev.provider and sub.provider_subscription_id and new_sub_id and sub.provider_subscription_id != new_sub_id:
        # an event about a different subscription of the same user (e.g. an old one being canceled after a re-subscription)
        if ent.has_access(sub) and (ev.status in _TERMINAL):
            return sub, "other_subscription_ignored"
    elif sub.provider_updated_at and ev.created_at < sub.provider_updated_at and sub.provider_subscription_id == new_sub_id:
        return sub, "stale_ignored"
    sub.provider, sub.source = ev.provider, ev.provider
    if ev.customer_id:
        sub.provider_customer_id = ev.customer_id
    if new_sub_id:
        sub.provider_subscription_id = new_sub_id
    if ev.price_id:
        sub.price_id = ev.price_id
    if ev.status:
        sub.status = ev.status
    if ev.status in _TERMINAL:
        sub.plan = "FREE"
        sub.grace_until = None
    else:
        if ev.plan:
            sub.plan = ev.plan
        elif ev.status in ("active", "trialing") and sub.plan not in ent.PAID:
            # a paying customer whose price we cannot map to a plan: never silently leave them on FREE - fail so it is visible and retried
            raise ValueError(f"price {ev.price_id!r} is not mapped to a plan (check {ev.provider.upper()}_PRICE_PRO / _PREMIUM)")
        if ev.status in ("active", "trialing"):
            sub.grace_until = None
    if ev.period_start:
        sub.current_period_start = ev.period_start
    if ev.period_end:
        sub.current_period_end = ev.period_end
    if ev.cancel_at_period_end is not None:
        sub.cancel_at_period_end = ev.cancel_at_period_end
    if ev.status == "canceled":
        sub.canceled_at = ev.canceled_at or ev.created_at
    sub.expires_at = None
    sub.provider_updated_at = ev.created_at
    return sub, f"subscription_{ev.status or 'updated'}"


def _find_subscription(db: Session, ev: NormalizedEvent, user_id: str | None) -> Subscription | None:
    if ev.subscription_id:
        s = db.scalar(select(Subscription).where(Subscription.provider == ev.provider, Subscription.provider_subscription_id == ev.subscription_id))
        if s:
            return s
    return db.scalar(select(Subscription).where(Subscription.user_id == user_id)) if user_id else None


def apply_event(db: Session, ev: NormalizedEvent) -> tuple[str, str | None, str | None]:
    """Mutate subscription state for one verified event. Returns (outcome, user_id, subscription_id). Does not commit."""
    if ev.kind == "ignored":
        return "not_relevant", None, None
    if ev.kind == "check":
        # Pre-payment validation probe (CloudPayments' Check notification, sent before any money moves). Read-only: it never
        # writes a Subscription/PaymentEvent row. The amount/currency/plan check already ran in normalize(); only the
        # AccountId -> real-user check needs the database, so it happens here.
        user_id = _resolve_user(db, ev)
        if not user_id:
            return "check_rejected_unknown_account", None, None
        if ev.status != "valid":
            return "check_rejected_amount_mismatch", user_id, None
        return "check_ok", user_id, None
    user_id = _resolve_user(db, ev)
    if not user_id and ev.user_hint and ev.kind in ("payment_failed", "payment_succeeded") and db.get(User, ev.user_hint):
        # Stripe does not order deliveries: an invoice can arrive before any event that links this subscription/customer to the user.
        # The subscription metadata (written by our own checkout, delivered under a verified signature) tells us who it is for, so the
        # delivery is acknowledged instead of failing with 500. Nothing is applied: no stored link proves the subscription is theirs yet,
        # and the subscription events that follow carry the authoritative state (status, plan, period).
        return "awaiting_subscription", ev.user_hint, None
    if ev.kind == "customer_link":
        if not user_id:
            raise LookupError("cannot resolve user for customer link")
        _link_customer(db, ev, user_id)
        return "customer_linked", user_id, None
    if not user_id:
        raise LookupError("cannot resolve user for event")
    if ev.kind == "subscription":
        _link_customer(db, ev, user_id)
        sub, outcome = _apply_subscription(db, ev, user_id)
        _audit(db, user_id, "billing.webhook.subscription", sub.id, provider=ev.provider, event=ev.event_id, status=sub.status, plan=sub.plan, outcome=outcome)
        return outcome, user_id, sub.id
    sub = _find_subscription(db, ev, user_id)
    if not sub:
        return "no_subscription", user_id, None
    # Invoice/transaction events are ordered only against other invoice/transaction events (payment_event_at). They never touch
    # provider_updated_at, so a payment event can not make a legitimate, not-yet-applied subscription event look stale.
    if ev.kind == "payment_failed":
        if sub.payment_event_at and ev.created_at < sub.payment_event_at:
            return "stale_ignored", user_id, sub.id
        if sub.status in ("active", "trialing", "past_due"):
            if sub.status != "past_due" or not sub.grace_until:
                sub.grace_until = utcnow() + timedelta(days=settings.BILLING_GRACE_DAYS)
            sub.status = "past_due"
            sub.payment_event_at = ev.created_at
            _audit(db, user_id, "billing.webhook.payment_failed", sub.id, provider=ev.provider, event=ev.event_id, grace_until=sub.grace_until.isoformat())
            return "past_due", user_id, sub.id
        return "not_applicable", user_id, sub.id
    if ev.kind == "payment_succeeded":
        # An older success must not undo a newer failure, nor a newer subscription state (e.g. an already-applied past_due update).
        newest_payment = not (sub.payment_event_at and ev.created_at < sub.payment_event_at)
        newer_state = bool(sub.provider_updated_at and ev.created_at < sub.provider_updated_at)
        if sub.status == "past_due" and newest_payment and not newer_state:
            sub.status, sub.grace_until = "active", None
        if ev.period_end and sub.status in ("active", "trialing") and (not sub.current_period_end or ev.period_end > sub.current_period_end):
            sub.current_period_start, sub.current_period_end = ev.period_start or sub.current_period_start, ev.period_end
        sub.payment_event_at = max(filter(None, [sub.payment_event_at, ev.created_at]))
        _audit(db, user_id, "billing.webhook.payment_succeeded", sub.id, provider=ev.provider, event=ev.event_id, status=sub.status)
        return "payment_recorded", user_id, sub.id
    if ev.kind == "refund":
        if ev.refund_full and settings.REFUND_REVOKES_ACCESS:
            sub.status, sub.plan, sub.grace_until = "refunded", "FREE", None
            sub.provider_updated_at = max(filter(None, [sub.provider_updated_at, ev.created_at]))
            _audit(db, user_id, "billing.webhook.refund", sub.id, provider=ev.provider, event=ev.event_id, full=True)
            return "refunded_access_revoked", user_id, sub.id
        _audit(db, user_id, "billing.webhook.refund", sub.id, provider=ev.provider, event=ev.event_id, full=ev.refund_full)
        return "refund_recorded", user_id, sub.id
    return "not_relevant", user_id, sub.id


def process_webhook(db: Session, provider_name: str, payload: bytes, headers: Mapping[str, str], now: float | None = None, notification_type: str | None = None) -> dict:
    """Authenticate, de-duplicate and apply one webhook delivery. Raises WebhookError (-> 400) or BillingError (-> 5xx so the provider retries).

    `notification_type` is only used by providers whose webhook URL itself carries the event kind (see PaymentProvider.verify_webhook).
    """
    provider = get_provider(provider_name)
    if not provider.webhook_configured():
        raise BillingError("Webhook signing secret is not configured; refusing unauthenticated events.", 503, "webhook_not_configured")
    event = provider.verify_webhook(payload, headers, now, **({"notification_type": notification_type} if notification_type is not None else {}))  # raises WebhookError
    ev = provider.normalize(event)

    if ev.kind == "check":
        # A pre-payment validation probe: nothing has happened yet to de-duplicate or store (see apply_event()).
        outcome, user_id, _sub_id = apply_event(db, ev)
        return {"status": outcome, "outcome": outcome, "event_id": ev.event_id}

    row = db.scalar(select(PaymentEvent).where(PaymentEvent.provider == provider.name, PaymentEvent.event_id == ev.event_id))
    if row and row.status in ("processed", "ignored"):
        return {"status": "duplicate", "event_id": ev.event_id}
    if row is None:
        row = PaymentEvent(provider=provider.name, event_id=ev.event_id, event_type=ev.event_type, payload=event, occurred_at=ev.created_at, status="received")
        db.add(row)
        try:
            db.commit()
        except IntegrityError:  # a concurrent delivery of the same event won the race
            db.rollback()
            return {"status": "duplicate", "event_id": ev.event_id}
    else:
        row.attempts += 1
        db.commit()
    row_id = row.id
    try:
        outcome, user_id, sub_id = apply_event(db, ev)
        row = db.get(PaymentEvent, row_id)
        row.status = "processed" if outcome not in ("not_relevant", "stale_ignored", "other_subscription_ignored", "not_applicable", "no_subscription", "awaiting_subscription") else "ignored"
        row.outcome, row.user_id, row.subscription_id, row.processed_at, row.error = outcome, user_id, sub_id, utcnow(), ""
        db.commit()  # subscription changes, audit rows and the event record become durable together
        logger.info("billing event %s (%s) -> %s", ev.event_id, ev.event_type, outcome)
        return {"status": row.status, "outcome": outcome, "event_id": ev.event_id}
    except LookupError as e:
        db.rollback()
        row = db.get(PaymentEvent, row_id)
        row.error = str(e)
        if row.attempts >= MAX_UNRESOLVED_ATTEMPTS:
            row.status, row.outcome, row.processed_at = "ignored", "unresolved_user_gave_up", utcnow()
            db.commit()
            return {"status": "ignored", "outcome": "unresolved_user_gave_up", "event_id": ev.event_id}
        row.status = "failed"
        db.commit()
        raise BillingError("Event could not be matched to a user yet; the provider should retry.", 500, "unresolved") from e
    except Exception as e:  # noqa: BLE001 - any failure leaves no partial subscription state and asks the provider to retry
        db.rollback()
        row = db.get(PaymentEvent, row_id)
        row.status, row.error = "failed", f"{type(e).__name__}: {e}"[:500]
        db.commit()
        logger.exception("billing event %s failed", ev.event_id)
        raise BillingError("Event processing failed.", 500, "processing_failed") from e


def reprocess_event(db: Session, event_row: PaymentEvent) -> dict:
    """Admin action: re-apply a stored event (e.g. one that failed because the user link was missing at the time)."""
    provider = get_provider(event_row.provider)
    ev = provider.normalize(event_row.payload)
    event_row.attempts += 1
    try:
        outcome, user_id, sub_id = apply_event(db, ev)
    except LookupError as e:
        db.rollback()
        event_row = db.get(PaymentEvent, event_row.id)
        event_row.error = str(e)
        db.commit()
        raise BillingError(str(e), 409, "unresolved") from e
    event_row.status, event_row.outcome, event_row.user_id, event_row.subscription_id, event_row.processed_at, event_row.error = "processed", outcome, user_id, sub_id, utcnow(), ""
    db.commit()
    return {"status": "processed", "outcome": outcome}


__all__ = ["start_checkout", "change_plan", "cancel", "resume", "portal", "process_webhook", "reprocess_event", "apply_event", "WebhookError"]
