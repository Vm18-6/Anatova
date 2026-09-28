"""CloudPayments (https://cloudpayments.ru) - ANATOVA's primary processor for the Russian market (Mir, Visa, Mastercard).

Sources for every field/endpoint/code used below: the official English developer portal https://developers.cloudpayments.ru/en/
(API reference, Orders/"Pay by Link" API, Subscriptions API, Notifications reference) and CloudPayments' own open-source
integrations (e.g. github.com/cloudpayments/CMS-PrestaShop-CP) for the Content-HMAC verification code. Nothing here is guessed.

Architecture differences from Stripe/Paddle (documented, not hidden - see docs/PAYMENTS.md "CloudPayments" section):

  * No hosted "Checkout Session" object: ANATOVA uses the Orders API ("Pay by Link", POST /orders/create), which returns a
    CloudPayments-hosted payment page URL. CloudPayments collects the card there; ANATOVA never sees card data. Passing
    SubscriptionBehavior=CreateMonthly makes CloudPayments create the recurring subscription itself after the first payment
    succeeds - no separate token-collection step is needed on ANATOVA's side.
  * No "customer" object. AccountId (CloudPayments) = ANATOVA's user_id directly, on every notification. create_customer()
    therefore makes no API call: there is nothing to create.
  * No hosted self-service billing portal API. supports_portal = False; the "manage billing" button is hidden for these users
    (see app/services/entitlements.billing_summary), and cancel/change-plan are done through ANATOVA's own UI instead.
  * Cancellation is immediate and irreversible via the API (there is no "cancel at the end of the paid period" and no way to
    undo a cancellation). supports_scheduled_cancellation = False, supports_resume = False: cancel() always cancels now, and
    resume() refuses with a clear error instead of pretending to support it.
  * subscriptions/update (plan/amount change) returns its result synchronously over the same authenticated server-to-server
    HTTPS call used to create the subscription; CloudPayments does not push a separate asynchronous notification for a bare
    amount change. confirms_plan_change_synchronously = True: ANATOVA trusts that authenticated response immediately, the same
    trust level as a signed webhook, instead of waiting forever for a notification that will not arrive.
  * One webhook URL per notification type (Back Office setting), not one URL with a `type` field in the body: ANATOVA exposes
    /api/billing/webhook/cloudpayments/{Check|Pay|Fail|Confirm|Refund|Recurrent|Cancel} and passes the path segment in as
    `notification_type`.
  * The notification body is application/x-www-form-urlencoded, not JSON, and the accept/reject response CloudPayments expects
    is {"code": N} (0 = success), not an HTTP 200 with an arbitrary body - see webhook_ack().
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from urllib.parse import parse_qsl

import httpx

from app.core.config import settings
from app.payments.base import PAID_PLANS, BillingError, CheckoutSession, NormalizedEvent, PaymentProvider, WebhookError

API = "https://api.cloudpayments.ru"

# Response codes CloudPayments expects in the JSON body of a notification reply. Source: the official notification reference
# ("Check notification processing responses") together with CloudPayments' published client constants (e.g.
# github.com/xjl0/cloudpayments constants.go): SUCCESS=0, UNKNOWN_INVOICE_ID=10, INVALID_ACCOUNT_ID=11, INVALID_AMOUNT=12,
# REJECTED=13, EXPIRED=20. ANATOVA only ever needs SUCCESS / INVALID_ACCOUNT_ID / INVALID_AMOUNT.
CODE_SUCCESS = 0
CODE_UNKNOWN_INVOICE_ID = 10
CODE_INVALID_ACCOUNT_ID = 11
CODE_INVALID_AMOUNT = 12
CODE_REJECTED = 13

_REJECT_CODE = {
    "check_rejected_unknown_account": CODE_INVALID_ACCOUNT_ID,
    "check_rejected_amount_mismatch": CODE_INVALID_AMOUNT,
}

# CloudPayments Recurrent-notification subscription statuses -> ANATOVA's provider-neutral status vocabulary.
_STATUS = {"Active": "active", "PastDue": "past_due", "Cancelled": "canceled", "Rejected": "canceled", "Expired": "expired"}


def _amount_str(value: str) -> str:
    """Canonical "990.00" form so price_id()/plan_for_price() compare reliably regardless of trailing-zero formatting."""
    return f"{float(value):.2f}"


class CloudPaymentsProvider(PaymentProvider):
    name = "cloudpayments"

    # ------------------------------------------------------------------ capability flags (see module docstring)
    supports_scheduled_cancellation = False
    supports_resume = False
    supports_portal = False
    confirms_plan_change_synchronously = True

    # ------------------------------------------------------------------ configuration
    def configured(self) -> bool:
        return bool(settings.CLOUDPAYMENTS_PUBLIC_ID and settings.CLOUDPAYMENTS_API_SECRET)

    def webhook_configured(self) -> bool:
        return bool(settings.CLOUDPAYMENTS_API_SECRET)  # the same secret signs notifications (Content-HMAC) and authenticates the API

    def mode(self) -> str:
        if not self.configured():
            return "unconfigured"
        # CloudPayments does not key test vs live by credential shape (one PublicId/ApiSecret pair serves both); this is
        # informational only (shown by /api/billing/config), set by the merchant in .env, not inferred from the secret.
        return "test" if settings.CLOUDPAYMENTS_TEST_MODE else "live"

    def price_id(self, plan: str) -> str:
        if plan not in PAID_PLANS:
            raise BillingError("Only PRO and PREMIUM can be purchased.", 422, "invalid_plan")
        amount = settings.CLOUDPAYMENTS_PRICE_PRO if plan == "PRO" else settings.CLOUDPAYMENTS_PRICE_PREMIUM
        if not amount:
            raise BillingError(f"No CloudPayments price is configured for {plan} (CLOUDPAYMENTS_PRICE_{plan}).", 503, "billing_not_configured")
        return _amount_str(amount)

    def plan_for_price(self, price_id: str | None) -> str | None:
        if not price_id:
            return None
        try:
            amount = _amount_str(price_id)
        except ValueError:
            return None
        if settings.CLOUDPAYMENTS_PRICE_PRO and amount == _amount_str(settings.CLOUDPAYMENTS_PRICE_PRO):
            return "PRO"
        if settings.CLOUDPAYMENTS_PRICE_PREMIUM and amount == _amount_str(settings.CLOUDPAYMENTS_PRICE_PREMIUM):
            return "PREMIUM"
        return None

    # ------------------------------------------------------------------ HTTP
    def _call(self, path: str, data: dict) -> dict:
        if not self.configured():
            raise BillingError("CloudPayments is not configured (CLOUDPAYMENTS_PUBLIC_ID / CLOUDPAYMENTS_API_SECRET).", 503, "billing_not_configured")
        try:
            with self._client() as c:
                r = c.post(f"{API}{path}", json={k: v for k, v in data.items() if v is not None}, auth=(settings.CLOUDPAYMENTS_PUBLIC_ID, settings.CLOUDPAYMENTS_API_SECRET))
        except httpx.HTTPError as e:
            raise BillingError(f"Could not reach CloudPayments ({type(e).__name__}).", 502) from e
        if r.status_code >= 500:
            raise BillingError(f"CloudPayments: HTTP {r.status_code}", 502)
        try:
            body = r.json()
        except ValueError as e:
            raise BillingError(f"CloudPayments returned a non-JSON response (HTTP {r.status_code}).", 502) from e
        # CloudPayments answers business-logic failures (e.g. "subscription not found") with HTTP 200 and Success: false,
        # same as a malformed request; either way there is no result to act on.
        if r.status_code >= 400 or body.get("Success") is False:
            raise BillingError(f"CloudPayments: {body.get('Message') or f'HTTP {r.status_code}'}", 422)
        return body

    # ------------------------------------------------------------------ operations
    def create_customer(self, *, user_id: str, email: str, name: str) -> str:
        # No customer object exists in the CloudPayments API; AccountId (= user_id) plays that role on every request/notification.
        return user_id

    def create_checkout(self, *, user_id: str, customer_id: str, plan: str, success_url: str, cancel_url: str) -> CheckoutSession:
        body = self._call("/orders/create", {
            "Amount": self.price_id(plan), "Currency": settings.CLOUDPAYMENTS_CURRENCY,
            "Description": f"ANATOVA {plan} subscription", "AccountId": user_id, "InvoiceId": user_id,
            "SubscriptionBehavior": "CreateMonthly",  # ANATOVA only offers monthly billing; CloudPayments creates the subscription itself on first success
            "SuccessRedirectUrl": success_url, "FailRedirectUrl": cancel_url,
            "JsonData": {"user_id": user_id, "plan": plan},  # copied back verbatim on the notification's own JsonData field, kept as a defensive secondary check only
        })
        model = body.get("Model") or {}
        url = model.get("Url")
        if not url:
            raise BillingError("CloudPayments did not return a payment page URL.", 502)
        return CheckoutSession(str(model.get("Id") or user_id), url)

    def create_portal(self, *, customer_id: str, return_url: str, subscription_id: str | None = None) -> str:
        raise BillingError("CloudPayments has no self-service billing portal; manage the subscription from the Subscription page directly.", 501, "portal_not_supported")

    def change_plan(self, *, subscription_id: str, plan: str, upgrade: bool) -> None:
        self._call("/subscriptions/update", {"Id": subscription_id, "Amount": self.price_id(plan)})

    def cancel(self, *, subscription_id: str, at_period_end: bool = True) -> None:
        # CloudPayments' subscriptions/cancel is always immediate; there is no "at the end of the paid period" option
        # (supports_scheduled_cancellation = False documents this to callers; `at_period_end` is accepted for interface
        # compatibility but has no effect here).
        self._call("/subscriptions/cancel", {"Id": subscription_id})

    def resume(self, *, subscription_id: str) -> None:
        raise BillingError("CloudPayments subscriptions cannot be resumed once cancelled; start a new checkout instead.", 409, "resume_not_supported")

    # ------------------------------------------------------------------ webhooks
    def verify_webhook(self, payload: bytes, headers: Mapping[str, str], now: float | None = None, notification_type: str | None = None) -> dict:
        secret = settings.CLOUDPAYMENTS_API_SECRET
        if not secret:
            raise WebhookError("webhook secret is not configured")
        header = next((v for k, v in headers.items() if k.lower() == "content-hmac"), "")
        if not header:
            raise WebhookError("missing Content-HMAC header")
        expected = base64.b64encode(hmac.new(secret.encode(), payload, hashlib.sha256).digest()).decode()
        if not hmac.compare_digest(expected, header):
            raise WebhookError("signature mismatch")
        content_type = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
        if "application/json" in content_type:
            try:
                fields = json.loads(payload)
            except ValueError as e:
                raise WebhookError("body is not valid JSON") from e
            if not isinstance(fields, dict):
                raise WebhookError("not a CloudPayments notification")
        else:
            fields = {k: v for k, v in parse_qsl(payload.decode("utf-8", errors="strict"), keep_blank_values=True)}
        if "TransactionId" not in fields:
            raise WebhookError("not a CloudPayments notification (missing TransactionId)")
        # CloudPayments notifications carry no signed timestamp of their own; replay protection is provided by the HMAC
        # covering the whole body (a replayed body still verifies, but produces the exact same, already-idempotent event id)
        # together with process_webhook()'s de-duplication by (provider, event_id). `now`/check_timestamp are unused here.
        fields["_notification_type"] = notification_type or ""
        return fields

    def normalize(self, event: dict) -> NormalizedEvent:
        ntype = event.get("_notification_type", "")
        raw_json = {}
        if event.get("JsonData"):
            try:
                raw_json = json.loads(event["JsonData"])
            except ValueError:
                raw_json = {}
        account_id = event.get("AccountId") or raw_json.get("user_id") or ""
        txn_id = str(event.get("TransactionId") or "")
        base = dict(provider=self.name, event_id=f"{ntype}:{txn_id}" if txn_id else f"{ntype}:{event.get('InvoiceId', '')}",
                    event_type=ntype, created_at=_parse_dt(event.get("DateTime")), raw={"type": ntype})
        sub_id = event.get("SubscriptionId") or None

        if ntype == "Check":
            amount, currency = event.get("Amount"), event.get("Currency")
            plan = self.plan_for_price(amount) if amount else None
            valid_amount = plan is not None and (not currency or currency == settings.CLOUDPAYMENTS_CURRENCY)
            status = "valid" if valid_amount else "amount_mismatch"  # AccountId existence is checked in service.apply_event (needs the DB)
            return NormalizedEvent(kind="check", user_id=account_id or None, status=status, plan=plan, **base)

        if ntype in ("Pay", "Fail"):
            return NormalizedEvent(
                kind="payment_succeeded" if ntype == "Pay" else "payment_failed",
                user_id=account_id or None, customer_id=account_id or None, subscription_id=sub_id, **base,
            )

        if ntype == "Confirm":
            # DMS (two-stage auth+confirm) capture confirmation. ANATOVA's own checkout always uses single-stage orders
            # (RequireConfirmation is never set), so this fires only for a transaction started outside ANATOVA's own flow;
            # handled the same as a successful payment rather than silently ignored, per the same "no faked equivalence,
            # no silent drop" principle as everything else here.
            return NormalizedEvent(kind="payment_succeeded", user_id=account_id or None, customer_id=account_id or None, subscription_id=sub_id, **base)

        if ntype == "Cancel":
            # DMS authorization voided before capture: no money was ever taken, so this is not a refund of a completed
            # payment. There is nothing for ANATOVA to undo (no subscription/entitlement was ever granted for an
            # unconfirmed authorization), so it is acknowledged without mutating any state.
            return NormalizedEvent(kind="ignored", user_id=account_id or None, **base)

        if ntype == "Refund":
            # Unlike Stripe (which pairs the refunded amount with the original charge's `amount` on the same object) or
            # Paddle (which sends an explicit `type: "full"|"partial"`), CloudPayments' Refund notification documents only
            # the refunded Amount itself, with no paired "original transaction amount" field to compare it against. Rather
            # than guess, ANATOVA never auto-revokes access for a CloudPayments refund (refund_full stays False here
            # regardless of REFUND_REVOKES_ACCESS): the refund is still recorded (audit row, outcome "refund_recorded"),
            # and an admin revokes access manually if the refund should end the subscription. See docs/PAYMENTS.md.
            return NormalizedEvent(kind="refund", user_id=account_id or None, customer_id=account_id or None, subscription_id=sub_id, refund_full=False, **base)

        if ntype == "Recurrent":
            status = _STATUS.get(event.get("Status", ""), event.get("Status"))
            amount = event.get("Amount")
            # NextTransactionDate is the only period-shaped field CloudPayments documents on this notification: the date of
            # the next scheduled charge, i.e. when the currently-paid period ends. There is no separate "period start" field.
            period_end = _parse_dt(event["NextTransactionDate"]) if event.get("NextTransactionDate") else None
            return NormalizedEvent(
                kind="subscription", user_id=account_id or None, customer_id=account_id or None, subscription_id=sub_id,
                plan=self.plan_for_price(amount) or (raw_json.get("plan") if raw_json.get("plan") in PAID_PLANS else None),
                price_id=_amount_str(amount) if amount else None, status=status, period_end=period_end, **base,
            )

        return NormalizedEvent(kind="ignored", user_id=account_id or None, **base)

    def webhook_ack(self, result: dict) -> dict:
        return {"code": _REJECT_CODE.get(result.get("outcome", ""), CODE_SUCCESS)}


def _parse_dt(value: str | None) -> datetime:
    """CloudPayments' own "yyyy-MM-dd HH:mm:ss" UTC format. Falls back to now() so a malformed/missing value never crashes normalize()."""
    if value:
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
            try:
                return datetime.strptime(value, fmt).replace(tzinfo=timezone.utc)
            except ValueError:
                continue
    return datetime.now(timezone.utc)
