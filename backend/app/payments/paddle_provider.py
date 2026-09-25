"""Paddle Billing (transactions, subscriptions, customer portal) over plain httpx. Paddle is the merchant of record.

Webhook signatures: `Paddle-Signature: ts=<unix>;h1=<hex>[;h1=<hex>]`, HMAC-SHA256 over "<ts>:<raw body>" with the endpoint secret key.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime, timezone

import httpx

from app.core.config import settings
from app.payments.base import (
    PAID_PLANS, BillingError, CheckoutSession, NormalizedEvent, PaymentProvider, WebhookError, check_timestamp, constant_time_any, from_iso, hmac_sha256_hex,
)

_STATUS = {"active": "active", "trialing": "trialing", "past_due": "past_due", "paused": "paused", "canceled": "canceled"}


class PaddleProvider(PaymentProvider):
    name = "paddle"

    @property
    def base(self) -> str:
        return "https://api.paddle.com" if settings.PADDLE_ENVIRONMENT == "production" else "https://sandbox-api.paddle.com"

    # ------------------------------------------------------------------ configuration
    def configured(self) -> bool:
        return bool(settings.PADDLE_API_KEY)

    def webhook_configured(self) -> bool:
        return bool(settings.PADDLE_WEBHOOK_SECRET)

    def mode(self) -> str:
        if not settings.PADDLE_API_KEY:
            return "unconfigured"
        return "live" if settings.PADDLE_ENVIRONMENT == "production" else "test"

    def price_id(self, plan: str) -> str:
        if plan not in PAID_PLANS:
            raise BillingError("Only PRO and PREMIUM can be purchased.", 422, "invalid_plan")
        pid = settings.PADDLE_PRICE_PRO if plan == "PRO" else settings.PADDLE_PRICE_PREMIUM
        if not pid:
            raise BillingError(f"No Paddle price is configured for {plan} (PADDLE_PRICE_{plan}).", 503, "billing_not_configured")
        return pid

    def plan_for_price(self, price_id: str | None) -> str | None:
        if price_id and price_id == settings.PADDLE_PRICE_PRO:
            return "PRO"
        if price_id and price_id == settings.PADDLE_PRICE_PREMIUM:
            return "PREMIUM"
        return None

    # ------------------------------------------------------------------ HTTP
    def _call(self, method: str, path: str, json_body: dict | None = None) -> dict:
        if not self.configured():
            raise BillingError("Paddle is not configured (PADDLE_API_KEY).", 503, "billing_not_configured")
        try:
            with self._client() as c:
                r = c.request(method, f"{self.base}{path}", headers={"Authorization": f"Bearer {settings.PADDLE_API_KEY}"}, json=json_body)
        except httpx.HTTPError as e:
            raise BillingError(f"Could not reach Paddle ({type(e).__name__}).", 502) from e
        body = r.json() if r.content else {}
        if r.status_code >= 400:
            err = body.get("error") or {}
            raise BillingError(f"Paddle: {err.get('detail') or err.get('code') or f'HTTP {r.status_code}'}", 502 if r.status_code >= 500 else 422)
        return body.get("data", body)

    # ------------------------------------------------------------------ operations
    def create_customer(self, *, user_id: str, email: str, name: str) -> str:
        body: dict = {"email": email, "custom_data": {"user_id": user_id}}
        if name:
            body["name"] = name
        return self._call("POST", "/customers", body)["id"]

    def create_checkout(self, *, user_id: str, customer_id: str, plan: str, success_url: str, cancel_url: str) -> CheckoutSession:
        # A transaction gets a hosted checkout URL; custom_data is copied onto the resulting subscription, so webhooks resolve the user.
        t = self._call("POST", "/transactions", {
            "items": [{"price_id": self.price_id(plan), "quantity": 1}], "customer_id": customer_id, "collection_mode": "automatic",
            "custom_data": {"user_id": user_id, "plan": plan}, "checkout": {"url": success_url},
        })
        url = (t.get("checkout") or {}).get("url")
        if not url:
            raise BillingError("Paddle did not return a checkout URL (configure a default payment link in the Paddle dashboard).", 502)
        return CheckoutSession(t["id"], url)

    def create_portal(self, *, customer_id: str, return_url: str, subscription_id: str | None = None) -> str:
        body = {"subscription_ids": [subscription_id]} if subscription_id else {}
        data = self._call("POST", f"/customers/{customer_id}/portal-sessions", body)
        return ((data.get("urls") or {}).get("general") or {}).get("overview") or ""

    def change_plan(self, *, subscription_id: str, plan: str, upgrade: bool) -> None:
        self._call("PATCH", f"/subscriptions/{subscription_id}", {
            "items": [{"price_id": self.price_id(plan), "quantity": 1}],
            "proration_billing_mode": "prorated_immediately" if upgrade else "do_not_bill",
            "custom_data": {"plan": plan},
        })

    def cancel(self, *, subscription_id: str, at_period_end: bool = True) -> None:
        self._call("POST", f"/subscriptions/{subscription_id}/cancel", {"effective_from": "next_billing_period" if at_period_end else "immediately"})

    def resume(self, *, subscription_id: str) -> None:
        self._call("PATCH", f"/subscriptions/{subscription_id}", {"scheduled_change": None})

    # ------------------------------------------------------------------ webhooks
    def verify_webhook(self, payload: bytes, headers: Mapping[str, str], now: float | None = None) -> dict:
        secret = settings.PADDLE_WEBHOOK_SECRET
        if not secret:
            raise WebhookError("webhook secret is not configured")
        header = next((v for k, v in headers.items() if k.lower() == "paddle-signature"), "")
        parts = [p.split("=", 1) for p in header.split(";") if "=" in p]
        ts = next((v for k, v in parts if k == "ts"), "")
        sigs = [v for k, v in parts if k == "h1"]
        if not ts.isdigit() or not sigs:
            raise WebhookError("missing or malformed signature header")
        check_timestamp(int(ts), now)
        expected = hmac_sha256_hex(secret, f"{ts}:{payload.decode('utf-8', errors='strict')}")
        if not constant_time_any(expected, sigs):
            raise WebhookError("signature mismatch")
        try:
            event = json.loads(payload)
        except ValueError as e:
            raise WebhookError("body is not valid JSON") from e
        if not isinstance(event, dict) or "event_id" not in event or "event_type" not in event:
            raise WebhookError("not a Paddle event")
        return event

    def normalize(self, event: dict) -> NormalizedEvent:
        etype = event.get("event_type", "")
        d = event.get("data") or {}
        base = dict(provider=self.name, event_id=event["event_id"], event_type=etype, created_at=from_iso(event.get("occurred_at")) or datetime.now(timezone.utc), raw={"type": etype})
        custom = d.get("custom_data") or {}

        if etype.startswith("subscription."):
            item = (d.get("items") or [{}])[0]
            price_id = (item.get("price") or {}).get("id") or item.get("price_id")
            period = d.get("current_billing_period") or {}
            sched = d.get("scheduled_change") or {}
            status = _STATUS.get(d.get("status", ""), d.get("status"))
            return NormalizedEvent(
                kind="subscription", user_id=custom.get("user_id"), customer_id=d.get("customer_id"), subscription_id=d.get("id"),
                plan=self.plan_for_price(price_id) or (custom.get("plan") if custom.get("plan") in PAID_PLANS else None), price_id=price_id, status=status,
                period_start=from_iso(period.get("starts_at")), period_end=from_iso(period.get("ends_at")),
                cancel_at_period_end=(sched.get("action") == "cancel") if "scheduled_change" in d else None, canceled_at=from_iso(d.get("canceled_at")), **base,
            )

        if etype in ("transaction.completed", "transaction.paid"):
            if not d.get("subscription_id"):
                return NormalizedEvent(kind="ignored", **base)
            period = d.get("billing_period") or {}
            return NormalizedEvent(kind="payment_succeeded" if d.get("origin") in ("subscription_recurring", "subscription_payment_method_change") else "customer_link",
                                   user_id=custom.get("user_id"), customer_id=d.get("customer_id"), subscription_id=d.get("subscription_id"),
                                   period_start=from_iso(period.get("starts_at")), period_end=from_iso(period.get("ends_at")), **base)

        if etype in ("transaction.payment_failed", "transaction.past_due"):
            return NormalizedEvent(kind="payment_failed", user_id=custom.get("user_id"), customer_id=d.get("customer_id"), subscription_id=d.get("subscription_id"), **base)

        if etype in ("adjustment.created", "adjustment.updated"):
            if d.get("action") == "refund" and d.get("status") == "approved":
                return NormalizedEvent(kind="refund", customer_id=d.get("customer_id"), subscription_id=d.get("subscription_id"), refund_full=d.get("type") == "full", **base)
            return NormalizedEvent(kind="ignored", **base)

        return NormalizedEvent(kind="ignored", **base)
