"""Stripe Billing (Checkout, Billing Portal, Subscriptions API v1) over plain httpx.

Webhook signatures: `Stripe-Signature: t=<unix>,v1=<hex>[,v1=<hex>]`, HMAC-SHA256 over "<t>.<raw body>" with the endpoint secret (whsec_...).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings
from app.payments.base import (
    PAID_PLANS, BillingError, CheckoutSession, NormalizedEvent, PaymentProvider, WebhookError, check_timestamp, constant_time_any, from_unix, hmac_sha256_hex,
)

API = "https://api.stripe.com/v1"
_STATUS = {"active": "active", "trialing": "trialing", "past_due": "past_due", "canceled": "canceled", "unpaid": "unpaid", "incomplete": "incomplete", "incomplete_expired": "expired", "paused": "paused"}


def flatten(data: Any, prefix: str = "") -> list[tuple[str, str]]:
    """Stripe's form encoding: nested dicts -> a[b]=c, lists -> a[0][b]=c, booleans -> true/false."""
    out: list[tuple[str, str]] = []
    if isinstance(data, dict):
        for k, v in data.items():
            out += flatten(v, f"{prefix}[{k}]" if prefix else str(k))
    elif isinstance(data, (list, tuple)):
        for i, v in enumerate(data):
            out += flatten(v, f"{prefix}[{i}]")
    elif data is not None:
        out.append((prefix, "true" if data is True else "false" if data is False else str(data)))
    return out


def _invoice_user_hint(invoice: dict, line: dict) -> str | None:
    """The ANATOVA user id that our checkout wrote into the subscription's metadata, as Stripe copies it onto subscription invoices.

    Newer API versions: invoice.parent.subscription_details.metadata; older: invoice.subscription_details.metadata; and the
    subscription line item carries a copy. Only ever a fallback (see service._resolve_user); a value that is not a known user is ignored there.
    """
    parent = invoice.get("parent")
    candidates = [
        ((parent.get("subscription_details") or {}).get("metadata") if isinstance(parent, dict) else None),
        (invoice.get("subscription_details") or {}).get("metadata") if isinstance(invoice.get("subscription_details"), dict) else None,
        line.get("metadata") if isinstance(line, dict) else None,
    ]
    for meta in candidates:
        uid = meta.get("user_id") if isinstance(meta, dict) else None
        if isinstance(uid, str) and uid:
            return uid
    return None


class StripeProvider(PaymentProvider):
    name = "stripe"

    # ------------------------------------------------------------------ configuration
    def configured(self) -> bool:
        return bool(settings.STRIPE_SECRET_KEY)

    def webhook_configured(self) -> bool:
        return bool(settings.STRIPE_WEBHOOK_SECRET)

    def mode(self) -> str:
        key = settings.STRIPE_SECRET_KEY
        if not key:
            return "unconfigured"
        return "live" if key.startswith(("sk_live_", "rk_live_")) else "test"

    def price_id(self, plan: str) -> str:
        if plan not in PAID_PLANS:
            raise BillingError("Only PRO and PREMIUM can be purchased.", 422, "invalid_plan")
        pid = settings.STRIPE_PRICE_PRO if plan == "PRO" else settings.STRIPE_PRICE_PREMIUM
        if not pid:
            raise BillingError(f"No Stripe price is configured for {plan} (STRIPE_PRICE_{plan}).", 503, "billing_not_configured")
        return pid

    def plan_for_price(self, price_id: str | None) -> str | None:
        if not price_id:
            return None
        if price_id and price_id == settings.STRIPE_PRICE_PRO:
            return "PRO"
        if price_id and price_id == settings.STRIPE_PRICE_PREMIUM:
            return "PREMIUM"
        return None

    # ------------------------------------------------------------------ HTTP
    def _call(self, method: str, path: str, data: dict | None = None, idempotency_key: str | None = None) -> dict:
        if not self.configured():
            raise BillingError("Stripe is not configured (STRIPE_SECRET_KEY).", 503, "billing_not_configured")
        headers = {"Authorization": f"Bearer {settings.STRIPE_SECRET_KEY}", "Content-Type": "application/x-www-form-urlencoded"}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        if settings.STRIPE_API_VERSION:
            headers["Stripe-Version"] = settings.STRIPE_API_VERSION
        try:
            with self._client() as c:
                r = c.request(method, f"{API}{path}", headers=headers, content=urlencode(flatten(data)).encode() if data else None)
        except httpx.HTTPError as e:
            raise BillingError(f"Could not reach Stripe ({type(e).__name__}).", 502) from e
        body = r.json() if r.content else {}
        if r.status_code >= 400:
            msg = (body.get("error") or {}).get("message") or f"HTTP {r.status_code}"
            raise BillingError(f"Stripe: {msg}", 502 if r.status_code >= 500 else 422 if r.status_code in (400, 402, 404) else 502)
        return body

    # ------------------------------------------------------------------ operations
    def create_customer(self, *, user_id: str, email: str, name: str) -> str:
        c = self._call("POST", "/customers", {"email": email, "name": name or None, "metadata": {"user_id": user_id}}, idempotency_key=f"anatova-customer-{user_id}")
        return c["id"]

    def create_checkout(self, *, user_id: str, customer_id: str, plan: str, success_url: str, cancel_url: str) -> CheckoutSession:
        s = self._call("POST", "/checkout/sessions", {
            "mode": "subscription", "customer": customer_id, "client_reference_id": user_id,
            "line_items": [{"price": self.price_id(plan), "quantity": 1}],
            "success_url": success_url, "cancel_url": cancel_url, "allow_promotion_codes": True,
            "metadata": {"user_id": user_id, "plan": plan},
            "subscription_data": {"metadata": {"user_id": user_id, "plan": plan}},  # copied onto the subscription: webhooks resolve the user without an API call
        })
        return CheckoutSession(s["id"], s["url"])

    def create_portal(self, *, customer_id: str, return_url: str, subscription_id: str | None = None) -> str:
        return self._call("POST", "/billing_portal/sessions", {"customer": customer_id, "return_url": return_url})["url"]

    def change_plan(self, *, subscription_id: str, plan: str, upgrade: bool) -> None:
        sub = self._call("GET", f"/subscriptions/{subscription_id}")
        items = (sub.get("items") or {}).get("data") or []
        if not items:
            raise BillingError("The subscription has no items.", 502)
        self._call("POST", f"/subscriptions/{subscription_id}", {
            "items": [{"id": items[0]["id"], "price": self.price_id(plan)}],
            "proration_behavior": "create_prorations" if upgrade else "none",
            "cancel_at_period_end": False, "metadata": {"plan": plan},
        })

    def cancel(self, *, subscription_id: str, at_period_end: bool = True) -> None:
        if at_period_end:
            self._call("POST", f"/subscriptions/{subscription_id}", {"cancel_at_period_end": True})
        else:
            self._call("DELETE", f"/subscriptions/{subscription_id}")

    def resume(self, *, subscription_id: str) -> None:
        self._call("POST", f"/subscriptions/{subscription_id}", {"cancel_at_period_end": False})

    # ------------------------------------------------------------------ webhooks
    def verify_webhook(self, payload: bytes, headers: Mapping[str, str], now: float | None = None) -> dict:
        secret = settings.STRIPE_WEBHOOK_SECRET
        if not secret:
            raise WebhookError("webhook secret is not configured")
        header = next((v for k, v in headers.items() if k.lower() == "stripe-signature"), "")
        parts = [p.split("=", 1) for p in header.split(",") if "=" in p]
        ts = next((v for k, v in parts if k == "t"), "")
        sigs = [v for k, v in parts if k == "v1"]
        if not ts.isdigit() or not sigs:
            raise WebhookError("missing or malformed signature header")
        check_timestamp(int(ts), now)
        expected = hmac_sha256_hex(secret, f"{ts}.{payload.decode('utf-8', errors='strict')}")
        if not constant_time_any(expected, sigs):
            raise WebhookError("signature mismatch")
        try:
            event = json.loads(payload)
        except ValueError as e:
            raise WebhookError("body is not valid JSON") from e
        if not isinstance(event, dict) or "id" not in event or "type" not in event:
            raise WebhookError("not a Stripe event")
        return event

    def normalize(self, event: dict) -> NormalizedEvent:
        etype = event.get("type", "")
        obj = (event.get("data") or {}).get("object") or {}
        base = dict(provider=self.name, event_id=event["id"], event_type=etype, created_at=from_unix(event.get("created")) or datetime.now(timezone.utc), raw={"type": etype})
        meta = obj.get("metadata") or {}

        if etype == "checkout.session.completed":
            if obj.get("mode") != "subscription":
                return NormalizedEvent(kind="ignored", **base)
            return NormalizedEvent(kind="customer_link", user_id=obj.get("client_reference_id") or meta.get("user_id"), customer_id=obj.get("customer"), subscription_id=obj.get("subscription"),
                                   email=(obj.get("customer_details") or {}).get("email") or obj.get("customer_email") or "", **base)

        if etype in ("customer.subscription.created", "customer.subscription.updated", "customer.subscription.deleted", "customer.subscription.paused", "customer.subscription.resumed"):
            item = (((obj.get("items") or {}).get("data")) or [{}])[0]
            price_id = (item.get("price") or {}).get("id")
            status = "canceled" if etype == "customer.subscription.deleted" else _STATUS.get(obj.get("status", ""), obj.get("status"))
            return NormalizedEvent(
                kind="subscription", user_id=meta.get("user_id"), customer_id=obj.get("customer"), subscription_id=obj.get("id"), plan=self.plan_for_price(price_id) or (meta.get("plan") if meta.get("plan") in PAID_PLANS else None),
                price_id=price_id, status=status,
                # API versions >= 2025-03-31 report the billing period on the subscription item instead of the subscription
                period_start=from_unix(obj.get("current_period_start") or item.get("current_period_start")), period_end=from_unix(obj.get("current_period_end") or item.get("current_period_end")),
                cancel_at_period_end=bool(obj.get("cancel_at_period_end")) or (obj.get("cancel_at") is not None and obj.get("cancel_at") == (obj.get("current_period_end") or item.get("current_period_end"))),
                canceled_at=from_unix(obj.get("canceled_at")), **base,
            )

        if etype in ("invoice.payment_failed", "invoice.paid", "invoice.payment_succeeded"):
            sub_id = obj.get("subscription") or (((obj.get("parent") or {}).get("subscription_details")) or {}).get("subscription")
            line = (((obj.get("lines") or {}).get("data")) or [{}])[0]
            period = line.get("period") or {}
            return NormalizedEvent(
                kind="payment_failed" if etype == "invoice.payment_failed" else "payment_succeeded", customer_id=obj.get("customer"), subscription_id=sub_id,
                user_hint=_invoice_user_hint(obj, line) if sub_id else None,
                period_start=from_unix(period.get("start")), period_end=from_unix(period.get("end")), **base,
            )

        if etype == "charge.refunded":
            full = bool(obj.get("refunded")) or (obj.get("amount") and obj.get("amount_refunded") == obj.get("amount"))
            return NormalizedEvent(kind="refund", customer_id=obj.get("customer"), refund_full=bool(full), **base)

        return NormalizedEvent(kind="ignored", **base)
