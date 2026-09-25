"""Billing: Stripe + Paddle checkout requests (wire format), webhook authentication, idempotency, replay protection, the subscription
lifecycle and its effect on entitlements.

The provider HTTP API is replaced by httpx.MockTransport and webhook signatures are produced with each provider's documented algorithm,
so this proves OUR side (request construction, verification, state machine, entitlements). It does not prove the real Stripe/Paddle
accounts accept the requests: see tests/test_live_payments.py, which runs only when sandbox credentials are present.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl

import httpx
import pytest
from sqlalchemy import delete, func, select, update

from app.core.config import settings
from app.db import session as dbsession
from app.db.models import AuditLog, PaymentCustomer, PaymentEvent, Subscription
from app.payments import PROVIDERS
from app.payments import service as billing
from app.payments.base import PaymentProvider

STRIPE_KEY = "sk_test_TESTKEY0123456789abcdef"
STRIPE_WH = "whsec_TESTSECRET0123456789"
S_PRO, S_PREM = "price_test_pro", "price_test_premium"
PADDLE_KEY = "pdl_sdbx_apikey_TESTKEY0123456789"
PADDLE_WH = "pdl_ntfset_TESTSECRET0123456789"
P_PRO, P_PREM = "pri_test_pro", "pri_test_premium"


# ----------------------------------------------------------------------------- helpers


def stripe_sig(payload: bytes, secret: str = STRIPE_WH, t: int | None = None) -> str:
    t = int(time.time()) if t is None else t
    return f"t={t},v1=" + hmac.new(secret.encode(), f"{t}.".encode() + payload, hashlib.sha256).hexdigest()


def paddle_sig(payload: bytes, secret: str = PADDLE_WH, ts: int | None = None) -> str:
    ts = int(time.time()) if ts is None else ts
    return f"ts={ts};h1=" + hmac.new(secret.encode(), f"{ts}:".encode() + payload, hashlib.sha256).hexdigest()


def body(event: dict) -> bytes:
    return json.dumps(event, separators=(",", ":")).encode()


def s_evt(etype: str, obj: dict, eid: str | None = None, created: int | None = None) -> dict:
    return {"id": eid or f"evt_{uuid.uuid4().hex[:16]}", "object": "event", "type": etype, "created": created or int(time.time()), "livemode": False, "data": {"object": obj}}


def s_sub(uid: str, *, sid="sub_1", cust="cus_1", price=S_PRO, status="active", start=None, end=None, cancel=False, item_period=False, meta_plan="PRO") -> dict:
    now = int(time.time())
    start, end = start or now, end or now + 30 * 86400
    obj = {"id": sid, "object": "subscription", "customer": cust, "status": status, "cancel_at_period_end": cancel, "metadata": {"user_id": uid, "plan": meta_plan}, "items": {"data": [{"id": "si_1", "price": {"id": price}}]}}
    if item_period:  # Stripe API >= 2025-03-31 reports the period on the subscription item
        obj["items"]["data"][0].update(current_period_start=start, current_period_end=end)
    else:
        obj.update(current_period_start=start, current_period_end=end)
    return obj


def p_evt(etype: str, data: dict, eid: str | None = None, occurred: datetime | None = None) -> dict:
    return {"event_id": eid or f"evt_{uuid.uuid4().hex[:20]}", "event_type": etype, "occurred_at": (occurred or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "notification_id": "ntf_1", "data": data}


def p_sub(uid: str, *, sid="sub_p1", cust="ctm_1", price=P_PRO, status="active", cancel_scheduled=False, end=None) -> dict:
    now = datetime.now(timezone.utc)
    end = end or now + timedelta(days=30)
    d = {"id": sid, "status": status, "customer_id": cust, "custom_data": {"user_id": uid, "plan": "PRO"}, "items": [{"price": {"id": price}, "status": "active"}],
         "current_billing_period": {"starts_at": now.isoformat().replace("+00:00", "Z"), "ends_at": end.isoformat().replace("+00:00", "Z")},
         "scheduled_change": {"action": "cancel", "effective_at": end.isoformat().replace("+00:00", "Z")} if cancel_scheduled else None}
    return d


def sub_of(uid: str) -> Subscription:
    with dbsession.SessionLocal() as s:
        return s.scalar(select(Subscription).where(Subscription.user_id == uid))


def plan_of(client, user) -> str:
    return client.get("/api/auth/me", headers=user["headers"]).json()["entitlements"]["plan"]


def post_stripe(client, event: dict, *, sig: str | None = None, payload: bytes | None = None, t: int | None = None):
    payload = payload or body(event)
    return client.post("/api/billing/webhook/stripe", content=payload, headers={"Stripe-Signature": sig or stripe_sig(payload, t=t), "Content-Type": "application/json"})


def post_paddle(client, event: dict, *, sig: str | None = None, payload: bytes | None = None, ts: int | None = None):
    payload = payload or body(event)
    return client.post("/api/billing/webhook/paddle", content=payload, headers={"Paddle-Signature": sig or paddle_sig(payload, ts=ts), "Content-Type": "application/json"})


@pytest.fixture(autouse=True)
def _clean_billing_tables():
    """Provider ids are globally unique in reality; tests reuse fixed ids (cus_1, sub_1), so start every test from a clean billing state."""
    with dbsession.SessionLocal() as s:
        s.execute(delete(PaymentEvent))
        s.execute(delete(PaymentCustomer))
        s.execute(update(Subscription).where(Subscription.provider.is_not(None)).values(provider=None, provider_subscription_id=None, provider_customer_id=None))
        s.commit()
    yield
    PaymentProvider.set_transport(None)


@pytest.fixture
def stripe_cfg(monkeypatch):
    for k, v in dict(PAYMENT_PROVIDER="stripe", STRIPE_SECRET_KEY=STRIPE_KEY, STRIPE_WEBHOOK_SECRET=STRIPE_WH, STRIPE_PRICE_PRO=S_PRO, STRIPE_PRICE_PREMIUM=S_PREM,
                     FRONTEND_URL="https://app.example.test", BILLING_GRACE_DAYS=7, BILLING_PERIOD_SLACK_DAYS=2, REFUND_REVOKES_ACCESS=True, WEBHOOK_TOLERANCE_SECONDS=300).items():
        monkeypatch.setattr(settings, k, v)


@pytest.fixture
def paddle_cfg(monkeypatch):
    for k, v in dict(PAYMENT_PROVIDER="paddle", PADDLE_API_KEY=PADDLE_KEY, PADDLE_WEBHOOK_SECRET=PADDLE_WH, PADDLE_PRICE_PRO=P_PRO, PADDLE_PRICE_PREMIUM=P_PREM,
                     PADDLE_ENVIRONMENT="sandbox", FRONTEND_URL="https://app.example.test", REFUND_REVOKES_ACCESS=True, WEBHOOK_TOLERANCE_SECONDS=300).items():
        monkeypatch.setattr(settings, k, v)


class Recorder:
    """Records provider API requests and answers like the real APIs would."""

    def __init__(self, flavour: str) -> None:
        self.flavour, self.requests, self.customers = flavour, [], 0

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.requests.append(r)
        path = r.url.path
        if self.flavour == "stripe":
            if path == "/v1/customers":
                self.customers += 1
                return httpx.Response(200, json={"id": f"cus_{self.customers}"})
            if path == "/v1/checkout/sessions":
                return httpx.Response(200, json={"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"})
            if path == "/v1/billing_portal/sessions":
                return httpx.Response(200, json={"url": "https://billing.stripe.com/p/session/test_1"})
            if path == "/v1/subscriptions/sub_1" and r.method == "GET":
                return httpx.Response(200, json={"id": "sub_1", "items": {"data": [{"id": "si_1"}]}})
            if path.startswith("/v1/subscriptions/"):
                return httpx.Response(200, json={"id": "sub_1"})
        else:
            if path == "/customers":
                self.customers += 1
                return httpx.Response(200, json={"data": {"id": f"ctm_{self.customers}"}})
            if path == "/transactions":
                return httpx.Response(200, json={"data": {"id": "txn_1", "checkout": {"url": "https://pay.paddle.io/hsc_1"}}})
            if path.endswith("/portal-sessions"):
                return httpx.Response(200, json={"data": {"urls": {"general": {"overview": "https://customer-portal.paddle.com/cpl_1"}}}})
            if path.startswith("/subscriptions/"):
                return httpx.Response(200, json={"data": {"id": "sub_p1"}})
        return httpx.Response(404, json={"error": {"message": "unexpected request"}})

    def form(self, r: httpx.Request) -> dict:
        return dict(parse_qsl(r.content.decode()))


@pytest.fixture
def stripe_api(stripe_cfg):
    rec = Recorder("stripe")
    PaymentProvider.set_transport(httpx.MockTransport(rec))
    return rec


@pytest.fixture
def paddle_api(paddle_cfg):
    rec = Recorder("paddle")
    PaymentProvider.set_transport(httpx.MockTransport(rec))
    return rec


# ============================================================================= Stripe: checkout and self-service (request construction)


def test_stripe_checkout_builds_a_subscription_session_and_grants_nothing(client, student, stripe_api):
    r = client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["url"].startswith("https://checkout.stripe.com/") and out["provider"] == "stripe" and out["mode"] == "test"
    sess = next(x for x in stripe_api.requests if x.url.path == "/v1/checkout/sessions")
    f = stripe_api.form(sess)
    assert f["mode"] == "subscription" and f["line_items[0][price]"] == S_PRO and f["line_items[0][quantity]"] == "1"
    assert f["client_reference_id"] == student["id"] and f["subscription_data[metadata][user_id]"] == student["id"] and f["subscription_data[metadata][plan]"] == "PRO"
    assert f["success_url"] == "https://app.example.test/subscription?checkout=success" and f["cancel_url"].endswith("checkout=cancelled")
    assert sess.headers["authorization"] == f"Bearer {STRIPE_KEY}" and sess.headers["content-type"].startswith("application/x-www-form-urlencoded")
    assert STRIPE_KEY not in r.text  # credentials never reach the browser
    # redirecting to checkout (or coming back from it) is not proof of payment
    assert plan_of(client, student) == "FREE"
    assert client.get("/api/subscription", headers=student["headers"]).json()["current"]["plan"] == "FREE"


def test_stripe_customer_is_created_once_and_reused(client, student, stripe_api):
    client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert stripe_api.customers == 1
    cust = next(x for x in stripe_api.requests if x.url.path == "/v1/customers")
    assert stripe_api.form(cust)["metadata[user_id]"] == student["id"] and cust.headers["idempotency-key"].startswith("anatova-customer-")
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(PaymentCustomer).where(PaymentCustomer.user_id == student["id"])) == 1


def test_checkout_validation_and_authorization(client, student, stripe_api, monkeypatch):
    assert client.post("/api/billing/checkout", json={"plan": "PRO"}).status_code == 401
    assert client.post("/api/billing/checkout", json={"plan": "FREE"}, headers=student["headers"]).status_code == 422
    assert client.post("/api/billing/checkout", json={"plan": "ENTERPRISE"}, headers=student["headers"]).status_code == 422
    monkeypatch.setattr(settings, "STRIPE_PRICE_PREMIUM", "")
    r = client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert r.status_code == 503 and r.json()["detail"]["code"] == "billing_not_configured"
    monkeypatch.setattr(settings, "FRONTEND_URL", "")
    monkeypatch.setattr(settings, "CORS_ORIGINS", "")
    assert client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"]).status_code == 503


def test_billing_without_a_provider_reports_503_and_never_simulates(client, student, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENT_PROVIDER", "")
    assert client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"]).status_code == 503
    assert client.get("/api/billing/config", headers=student["headers"]).json()["enabled"] is False


def test_provider_error_messages_never_leak_credentials(client, student, stripe_cfg):
    PaymentProvider.set_transport(httpx.MockTransport(lambda r: httpx.Response(401, json={"error": {"message": f"Invalid API Key provided: {STRIPE_KEY}"}})))
    r = client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    assert r.status_code >= 400 and STRIPE_KEY not in r.text


def test_config_endpoint_exposes_mode_but_no_secrets(client, student, stripe_cfg):
    c = client.get("/api/billing/config", headers=student["headers"]).json()
    assert c == {"provider": "stripe", "enabled": True, "mode": "test", "webhook_ready": True, "simulated": False}
    assert STRIPE_KEY not in json.dumps(c) and STRIPE_WH not in json.dumps(c)


# ============================================================================= Stripe: webhook authentication, replay protection


def test_valid_signed_subscription_event_activates_the_plan_via_the_webhook_only(client, student, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]))
    r = post_stripe(client, ev)
    assert r.status_code == 200 and r.json() == {"received": True, "status": "processed", "outcome": "subscription_active", "event_id": ev["id"]}
    assert plan_of(client, student) == "PRO"
    feats = client.get("/api/auth/me", headers=student["headers"]).json()["entitlements"]["features"]
    assert "search" in feats and "question_bank" in feats and "cases" not in feats
    sub = sub_of(student["id"])
    assert (sub.provider, sub.status, sub.plan, sub.provider_subscription_id, sub.provider_customer_id, sub.source) == ("stripe", "active", "PRO", "sub_1", "cus_1", "stripe")
    assert sub.current_period_end > datetime.now(timezone.utc) + timedelta(days=29) and sub.cancel_at_period_end is False and sub.price_id == S_PRO
    with dbsession.SessionLocal() as s:
        pe = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == ev["id"]))
        assert pe.status == "processed" and pe.user_id == student["id"] and pe.payload["type"] == "customer.subscription.created"
        assert s.scalar(select(AuditLog).where(AuditLog.action == "billing.webhook.subscription", AuditLog.user_id == student["id"]))
        assert s.scalar(select(PaymentCustomer).where(PaymentCustomer.user_id == student["id"], PaymentCustomer.provider_customer_id == "cus_1"))


@pytest.mark.parametrize("case", ["tampered_body", "wrong_secret", "no_header", "garbage_header", "no_v1", "stale_timestamp", "future_timestamp", "empty_body"])
def test_stripe_webhook_rejects_unauthenticated_requests_and_changes_nothing(client, student, stripe_cfg, case):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]))
    payload = body(ev)
    headers = {"Content-Type": "application/json"}
    if case == "tampered_body":
        headers["Stripe-Signature"] = stripe_sig(payload)
        payload = payload.replace(b'"PRO"', b'"PREMIUM"')
    elif case == "wrong_secret":
        headers["Stripe-Signature"] = stripe_sig(payload, secret="whsec_attacker")
    elif case == "garbage_header":
        headers["Stripe-Signature"] = "not-a-signature"
    elif case == "no_v1":
        headers["Stripe-Signature"] = f"t={int(time.time())}"
    elif case == "stale_timestamp":
        headers["Stripe-Signature"] = stripe_sig(payload, t=int(time.time()) - 3600)
    elif case == "future_timestamp":
        headers["Stripe-Signature"] = stripe_sig(payload, t=int(time.time()) + 3600)
    elif case == "empty_body":
        payload = b""
        headers["Stripe-Signature"] = stripe_sig(payload)
    r = client.post("/api/billing/webhook/stripe", content=payload, headers=headers)
    assert r.status_code == 400 and "signature" in r.text.lower()
    assert plan_of(client, student) == "FREE"
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.event_id == ev["id"])) == 0  # rejected events leave no record


def test_rejected_webhooks_are_audited(client, stripe_cfg):
    client.post("/api/billing/webhook/stripe", content=b"{}", headers={"Stripe-Signature": "t=1,v1=00"})
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(AuditLog).where(AuditLog.action == "billing.webhook_rejected"))


def test_webhook_is_refused_when_the_signing_secret_is_not_configured(client, student, stripe_cfg, monkeypatch):
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "")
    payload = body(s_evt("customer.subscription.created", s_sub(student["id"])))
    r = post_stripe(client, {}, payload=payload, sig=stripe_sig(payload, secret=""))
    assert r.status_code == 503 and plan_of(client, student) == "FREE"  # an unsigned/forgeable webhook is never accepted


def test_stripe_signature_accepts_any_matching_v1_during_secret_rotation(client, student, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]))
    payload = body(ev)
    t = int(time.time())
    good = stripe_sig(payload, t=t).split("v1=")[1]
    r = client.post("/api/billing/webhook/stripe", content=payload, headers={"Stripe-Signature": f"t={t},v1={'0' * 64},v1={good}"})
    assert r.status_code == 200 and plan_of(client, student) == "PRO"


def test_unknown_provider_and_oversized_payload(client, stripe_cfg):
    assert client.post("/api/billing/webhook/adyen", content=b"{}").status_code == 404
    big = b"x" * 1_100_000
    assert client.post("/api/billing/webhook/stripe", content=big, headers={"Stripe-Signature": stripe_sig(big)}).status_code == 413


def test_webhook_endpoints_need_no_login_but_other_billing_endpoints_do(client, stripe_cfg):
    for path in ("/api/billing/checkout", "/api/billing/change-plan", "/api/billing/cancel", "/api/billing/resume", "/api/billing/portal"):
        assert client.post(path, json={"plan": "PRO"}).status_code == 401
    assert client.get("/api/billing/config").status_code == 401


# ============================================================================= Stripe: idempotency, ordering, transactions


def test_duplicate_webhook_delivery_is_processed_once(client, student, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]), eid="evt_dup_1")
    assert post_stripe(client, ev).json()["status"] == "processed"
    with dbsession.SessionLocal() as s:  # tamper with state: a re-applied event would overwrite it
        sub = s.scalar(select(Subscription).where(Subscription.user_id == student["id"]))
        sub.cancel_at_period_end = True
        s.commit()
    again = post_stripe(client, ev)
    assert again.status_code == 200 and again.json()["status"] == "duplicate"
    assert sub_of(student["id"]).cancel_at_period_end is True  # untouched: the duplicate was not applied
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.event_id == "evt_dup_1")) == 1
        assert s.scalar(select(func.count()).select_from(Subscription).where(Subscription.user_id == student["id"])) == 1  # never a second subscription


def test_concurrent_duplicate_loses_the_race_gracefully(client, student, stripe_cfg, monkeypatch):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]), eid="evt_race_1")
    original = billing.apply_event
    calls = []

    def racing_apply(db, e):
        if not calls:  # while the first delivery is being processed, an identical one arrives and commits first
            calls.append(1)
            assert post_stripe(client, ev).json()["status"] in ("duplicate", "processed")
        return original(db, e)

    monkeypatch.setattr(billing, "apply_event", racing_apply)
    r = post_stripe(client, ev)
    assert r.status_code == 200
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.event_id == "evt_race_1")) == 1
        assert s.scalar(select(func.count()).select_from(Subscription).where(Subscription.user_id == student["id"])) == 1
    assert plan_of(client, student) == "PRO"


def test_out_of_order_events_never_resurrect_a_canceled_subscription(client, student, stripe_cfg):
    now = int(time.time())
    newer = s_evt("customer.subscription.deleted", s_sub(student["id"], status="canceled"), created=now)
    older = s_evt("customer.subscription.updated", s_sub(student["id"], status="active"), created=now - 600)
    assert post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"]), created=now - 3600)).status_code == 200
    assert plan_of(client, student) == "PRO"
    assert post_stripe(client, newer).status_code == 200 and plan_of(client, student) == "FREE"
    r = post_stripe(client, older)  # delivered late
    assert r.status_code == 200 and r.json()["status"] == "ignored"  # stale, acknowledged so the provider stops retrying
    assert plan_of(client, student) == "FREE" and sub_of(student["id"]).status == "canceled"
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(PaymentEvent.outcome).where(PaymentEvent.event_id == older["id"])) == "stale_ignored"


def test_processing_failure_rolls_back_and_the_retry_succeeds(client, student, stripe_cfg, monkeypatch):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]), eid="evt_tx_1")
    real = billing._apply_subscription

    def half_applied(db, e, user_id):
        sub, outcome = real(db, e, user_id)  # mutates the session ...
        raise RuntimeError("database went away")  # ... then fails before commit

    monkeypatch.setattr(billing, "_apply_subscription", half_applied)
    assert post_stripe(client, ev).status_code == 500
    assert plan_of(client, student) == "FREE" and sub_of(student["id"]) is not None and sub_of(student["id"]).provider is None  # nothing was applied
    with dbsession.SessionLocal() as s:
        pe = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == "evt_tx_1"))
        assert pe.status == "failed" and "database went away" in pe.error
    monkeypatch.setattr(billing, "_apply_subscription", real)
    assert post_stripe(client, ev).json()["status"] == "processed"  # the provider's retry
    assert plan_of(client, student) == "PRO"
    with dbsession.SessionLocal() as s:
        pe = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == "evt_tx_1"))
        assert pe.status == "processed" and pe.attempts == 2


def test_event_for_an_unknown_user_is_retried_then_given_up(client, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub("00000000-0000-0000-0000-000000000000"), eid="evt_orphan")
    for _ in range(billing.MAX_UNRESOLVED_ATTEMPTS - 1):
        assert post_stripe(client, ev).status_code == 500  # the provider will retry: the customer link may simply not exist yet
    final = post_stripe(client, ev)
    assert final.status_code == 200 and final.json()["status"] == "ignored"
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(PaymentEvent.outcome).where(PaymentEvent.event_id == "evt_orphan")) == "unresolved_user_gave_up"


def test_irrelevant_event_types_are_acknowledged_and_recorded(client, stripe_cfg):
    ev = s_evt("customer.created", {"id": "cus_x"})
    assert post_stripe(client, ev).json()["status"] == "ignored"


def test_a_paid_subscription_with_an_unmapped_price_fails_loudly_instead_of_staying_free(client, student, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub(student["id"], price="price_unknown", meta_plan="NONSENSE"), eid="evt_unmapped")
    assert post_stripe(client, ev).status_code == 500
    with dbsession.SessionLocal() as s:
        pe = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == "evt_unmapped"))
        assert pe.status == "failed" and "not mapped" in pe.error


def test_stored_events_do_not_contain_signatures_or_secrets(client, student, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub(student["id"]), eid="evt_store")
    post_stripe(client, ev)
    with dbsession.SessionLocal() as s:
        pe = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == "evt_store"))
        dump = json.dumps(pe.payload)
    assert STRIPE_WH not in dump and STRIPE_KEY not in dump and "v1=" not in dump


# ============================================================================= Stripe: subscription lifecycle -> entitlements


def _activate(client, user, plan_price=S_PRO, **kw):
    assert post_stripe(client, s_evt("customer.subscription.created", s_sub(user["id"], price=plan_price, **kw))).status_code == 200


def test_renewal_extends_the_period(client, student, stripe_cfg):
    _activate(client, student)
    old_end = sub_of(student["id"]).current_period_end
    new_end = int((old_end + timedelta(days=30)).timestamp())
    inv = {"id": "in_1", "customer": "cus_1", "subscription": "sub_1", "lines": {"data": [{"period": {"start": int(old_end.timestamp()), "end": new_end}}]}}
    assert post_stripe(client, s_evt("invoice.paid", inv)).json()["outcome"] == "payment_recorded"
    assert abs(sub_of(student["id"]).current_period_end.timestamp() - new_end) < 2


def test_failed_payment_keeps_access_during_grace_then_removes_it(client, student, stripe_cfg):
    _activate(client, student)
    inv = {"id": "in_2", "customer": "cus_1", "parent": {"subscription_details": {"subscription": "sub_1"}}}  # newer API shape
    assert post_stripe(client, s_evt("invoice.payment_failed", inv, created=int(time.time()) + 5)).json()["outcome"] == "past_due"
    sub = sub_of(student["id"])
    assert sub.status == "past_due" and sub.grace_until > datetime.now(timezone.utc) + timedelta(days=6)
    assert plan_of(client, student) == "PRO"  # grace period
    with dbsession.SessionLocal() as s:
        s.scalar(select(Subscription).where(Subscription.user_id == student["id"])).grace_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        s.commit()
    assert plan_of(client, student) == "FREE"  # grace expired
    inv2 = {"id": "in_3", "customer": "cus_1", "subscription": "sub_1", "lines": {"data": [{"period": {"start": int(time.time()), "end": int(time.time()) + 30 * 86400}}]}}
    post_stripe(client, s_evt("invoice.payment_succeeded", inv2, created=int(time.time()) + 10))
    assert sub_of(student["id"]).status == "active" and plan_of(client, student) == "PRO"  # the retry succeeded


def test_stripe_status_past_due_from_the_subscription_object_without_grace_denies_access(client, student, stripe_cfg):
    post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"], status="past_due")))
    assert plan_of(client, student) == "FREE"  # no grace window recorded -> no paid access


def test_cancel_at_period_end_keeps_access_until_the_period_ends(client, student, stripe_cfg):
    _activate(client, student)
    post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], cancel=True), created=int(time.time()) + 5))
    summary = client.get("/api/subscription", headers=student["headers"]).json()["billing"]
    assert plan_of(client, student) == "PRO" and summary["cancel_at_period_end"] is True and summary["status"] == "active" and summary["renews_at"]
    post_stripe(client, s_evt("customer.subscription.deleted", s_sub(student["id"], status="canceled"), created=int(time.time()) + 10))
    assert plan_of(client, student) == "FREE" and sub_of(student["id"]).canceled_at is not None
    assert client.get("/api/subscription", headers=student["headers"]).json()["billing"]["status"] == "canceled"


def test_missed_renewal_webhook_lapses_access_after_the_slack_window(client, student, stripe_cfg):
    _activate(client, student, start=int(time.time()) - 40 * 86400, end=int(time.time()) - 5 * 86400)
    assert plan_of(client, student) == "FREE"  # period ended more than BILLING_PERIOD_SLACK_DAYS ago and no renewal arrived
    _activate_again = s_evt("customer.subscription.updated", s_sub(student["id"], start=int(time.time()), end=int(time.time()) + 30 * 86400), created=int(time.time()) + 20)
    post_stripe(client, _activate_again)
    assert plan_of(client, student) == "PRO"


def test_a_recently_ended_period_is_tolerated_for_a_delayed_renewal_webhook(client, student, stripe_cfg):
    _activate(client, student, start=int(time.time()) - 31 * 86400, end=int(time.time()) - 3600)
    assert plan_of(client, student) == "PRO"


def test_upgrade_and_downgrade_change_entitlements(client, student, stripe_cfg):
    _activate(client, student)
    assert client.get("/api/cases", headers=student["headers"]).status_code == 403
    post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], price=S_PREM, meta_plan="PREMIUM"), created=int(time.time()) + 5))
    assert plan_of(client, student) == "PREMIUM" and client.get("/api/cases", headers=student["headers"]).status_code == 200
    post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], price=S_PRO), created=int(time.time()) + 10))
    assert plan_of(client, student) == "PRO" and client.get("/api/cases", headers=student["headers"]).status_code == 403


def test_price_to_plan_mapping_wins_over_metadata(client, student, stripe_cfg):
    post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"], price=S_PRO, meta_plan="PREMIUM")))  # metadata claims PREMIUM, the price is PRO
    assert plan_of(client, student) == "PRO"


def test_new_api_version_reports_the_period_on_the_item(client, student, stripe_cfg):
    _activate(client, student, item_period=True)
    assert sub_of(student["id"]).current_period_end > datetime.now(timezone.utc) + timedelta(days=29)


def test_full_refund_revokes_access_partial_refund_does_not(client, student, stripe_cfg):
    _activate(client, student)
    partial = {"id": "ch_1", "customer": "cus_1", "amount": 1900, "amount_refunded": 500, "refunded": False}
    assert post_stripe(client, s_evt("charge.refunded", partial, created=int(time.time()) + 5)).json()["outcome"] == "refund_recorded"
    assert plan_of(client, student) == "PRO"
    full = {"id": "ch_1", "customer": "cus_1", "amount": 1900, "amount_refunded": 1900, "refunded": True}
    assert post_stripe(client, s_evt("charge.refunded", full, created=int(time.time()) + 10)).json()["outcome"] == "refunded_access_revoked"
    assert plan_of(client, student) == "FREE" and sub_of(student["id"]).status == "refunded"


def test_refund_policy_is_configurable(client, student, stripe_cfg, monkeypatch):
    monkeypatch.setattr(settings, "REFUND_REVOKES_ACCESS", False)
    _activate(client, student)
    post_stripe(client, s_evt("charge.refunded", {"id": "ch_2", "customer": "cus_1", "amount": 1900, "amount_refunded": 1900, "refunded": True}, created=int(time.time()) + 5))
    assert plan_of(client, student) == "PRO"


# ----------------------------------------------------------------------------- event ordering: invoice events vs subscription events


def _invoice(created_period_end: int | None = None, *, iid="in_o", sub="sub_1") -> dict:
    now = int(time.time())
    return {"id": iid, "customer": "cus_1", "subscription": sub, "lines": {"data": [{"period": {"start": now, "end": created_period_end or now + 30 * 86400}}]}}


def test_invoice_paid_does_not_make_an_older_subscription_event_stale(client, student, stripe_cfg):
    """Regression: invoice.paid used to advance the same freshness marker as subscription events, so a legitimate subscription event
    that was created before the invoice but delivered after it (e.g. a cancel-at-period-end confirmation) was silently dropped."""
    now = int(time.time())
    assert post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"]), created=now - 100)).status_code == 200
    assert post_stripe(client, s_evt("invoice.paid", _invoice(), created=now)).json()["outcome"] == "payment_recorded"
    late = s_evt("customer.subscription.updated", s_sub(student["id"], cancel=True), created=now - 50)  # older than the invoice, never applied
    r = post_stripe(client, late).json()
    assert r["status"] == "processed" and r["outcome"] == "subscription_active"
    sub = sub_of(student["id"])
    assert sub.cancel_at_period_end is True and plan_of(client, student) == "PRO"
    assert abs(sub.provider_updated_at.timestamp() - (now - 50)) < 2 and abs(sub.payment_event_at.timestamp() - now) < 2  # independent markers


def test_a_plan_upgrade_confirmation_delivered_after_the_invoice_is_applied(client, student, stripe_cfg):
    now = int(time.time())
    _activate(client, student)
    assert post_stripe(client, s_evt("invoice.paid", _invoice(), created=now + 20)).json()["outcome"] == "payment_recorded"
    assert post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], price=S_PREM), created=now + 10)).json()["outcome"] == "subscription_active"
    assert plan_of(client, student) == "PREMIUM"


def test_subscription_events_are_still_ordered_against_each_other(client, student, stripe_cfg):
    now = int(time.time())
    assert post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], price=S_PREM), created=now)).status_code == 200
    r = post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], price=S_PRO), created=now - 30)).json()  # older, arrives late
    assert r["status"] == "ignored" and r["outcome"] == "stale_ignored" and plan_of(client, student) == "PREMIUM"


@pytest.mark.parametrize("order", [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)])
@pytest.mark.parametrize("invoice_offset", [1, 3])  # the invoice is created before / after the final subscription update
def test_a_new_subscription_ends_active_whatever_the_delivery_order(client, student, stripe_cfg, order, invoice_offset):
    """Stripe does not guarantee delivery order. incomplete -> (invoice.paid) -> active must converge to PRO for every permutation."""
    t0 = int(time.time()) - 60
    events = [
        s_evt("customer.subscription.created", s_sub(student["id"], status="incomplete"), created=t0),
        s_evt("invoice.paid", _invoice(), created=t0 + invoice_offset),
        s_evt("customer.subscription.updated", s_sub(student["id"], status="active"), created=t0 + 2),
    ]
    retry = []
    for i in order:
        r = post_stripe(client, events[i])
        if r.status_code == 500:  # an invoice that arrives before any event names the user: answered 500 so that Stripe redelivers it later
            retry.append(events[i])
        else:
            assert r.status_code == 200
    for e in retry:
        assert post_stripe(client, e).status_code == 200
    sub = sub_of(student["id"])
    assert (sub.status, sub.plan) == ("active", "PRO") and plan_of(client, student) == "PRO"


def test_an_older_payment_success_cannot_undo_a_newer_payment_failure(client, student, stripe_cfg):
    now = int(time.time())
    _activate(client, student)
    assert post_stripe(client, s_evt("invoice.payment_failed", _invoice(iid="in_f"), created=now + 10)).json()["outcome"] == "past_due"
    assert post_stripe(client, s_evt("invoice.paid", _invoice(iid="in_old"), created=now + 5)).json()["outcome"] == "payment_recorded"  # delivered late
    assert sub_of(student["id"]).status == "past_due"
    assert post_stripe(client, s_evt("invoice.paid", _invoice(iid="in_new"), created=now + 20)).json()["outcome"] == "payment_recorded"
    assert sub_of(student["id"]).status == "active"


def test_an_older_payment_failure_after_a_newer_success_is_ignored(client, student, stripe_cfg):
    now = int(time.time())
    _activate(client, student)
    post_stripe(client, s_evt("invoice.payment_failed", _invoice(iid="in_f1"), created=now + 5))
    post_stripe(client, s_evt("invoice.paid", _invoice(iid="in_ok"), created=now + 20))
    r = post_stripe(client, s_evt("invoice.payment_failed", _invoice(iid="in_f2"), created=now + 10)).json()  # delivered late
    assert r["outcome"] == "stale_ignored" and sub_of(student["id"]).status == "active" and plan_of(client, student) == "PRO"


def test_a_payment_failure_still_starts_the_grace_window_if_the_past_due_subscription_update_came_first(client, student, stripe_cfg):
    now = int(time.time())
    _activate(client, student)
    post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], status="past_due"), created=now + 10))
    assert plan_of(client, student) == "FREE"  # past_due without a recorded grace window grants nothing
    assert post_stripe(client, s_evt("invoice.payment_failed", _invoice(iid="in_pf"), created=now + 5)).json()["outcome"] == "past_due"  # older, but a different kind of event
    assert plan_of(client, student) == "PRO" and sub_of(student["id"]).grace_until is not None


def test_a_refund_that_revoked_access_still_blocks_older_subscription_events(client, student, stripe_cfg):
    now = int(time.time())
    post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"]), created=now - 100))
    full = {"id": "ch_9", "customer": "cus_1", "amount": 1900, "amount_refunded": 1900, "refunded": True}
    assert post_stripe(client, s_evt("charge.refunded", full, created=now)).json()["outcome"] == "refunded_access_revoked"
    r = post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"]), created=now - 50)).json()  # says "active", but predates the refund
    assert r["outcome"] == "stale_ignored" and plan_of(client, student) == "FREE"


# ----------------------------------------------------------------------------- invoice arrives before any event that identifies the user


def _inv_meta(uid: str | None, shape: str = "parent", *, sub="sub_1", cust="cus_1", iid="in_h", end: int | None = None) -> dict:
    """A subscription invoice as Stripe sends it, with the subscription metadata in different places (see stripe_provider._invoice_user_hint)."""
    now = int(time.time())
    meta = {"user_id": uid, "plan": "PRO"} if uid else {}
    line = {"period": {"start": now, "end": end or now + 30 * 86400}, "metadata": meta if shape == "line" else {}}
    inv: dict = {"id": iid, "customer": cust, "lines": {"data": [line]}}
    if shape == "parent":  # current API versions (this is the payload Stripe sent in the sandbox run)
        inv["parent"] = {"type": "subscription_details", "quote_details": None, "subscription_details": {"subscription": sub, "metadata": meta}}
    elif shape == "legacy":
        inv["subscription"] = sub
        inv["subscription_details"] = {"metadata": meta}
    elif shape == "line":
        inv["subscription"] = sub
    else:
        raise AssertionError(shape)
    return inv


@pytest.mark.parametrize("shape", ["parent", "legacy", "line"])
def test_invoice_paid_before_any_linking_event_is_acknowledged_not_500(client, student, stripe_cfg, shape):
    """The sandbox finding: invoice.paid arrived first, no stored link named the user, the handler answered 500 ('cannot resolve user')."""
    t0 = int(time.time()) - 60
    ev = s_evt("invoice.paid", _inv_meta(student["id"], shape), created=t0 + 1)
    r = post_stripe(client, ev)
    assert r.status_code == 200 and r.json()["status"] == "ignored" and r.json()["outcome"] == "awaiting_subscription"
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == ev["id"]))
        assert (row.status, row.user_id, row.attempts, row.error) == ("ignored", student["id"], 1, "")
    sub = sub_of(student["id"])
    assert (sub.provider, sub.provider_subscription_id, sub.plan, sub.payment_event_at) == (None, None, "FREE", None)  # nothing was applied on a hint alone
    assert plan_of(client, student) == "FREE"
    # the subscription events that follow carry the authoritative state
    assert post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"], status="incomplete"), created=t0)).status_code == 200
    assert post_stripe(client, s_evt("customer.subscription.updated", s_sub(student["id"], status="active"), created=t0 + 2)).status_code == 200
    sub = sub_of(student["id"])
    assert (sub.status, sub.plan, sub.provider_subscription_id) == ("active", "PRO", "sub_1") and plan_of(client, student) == "PRO"
    assert post_stripe(client, ev, payload=body(ev)).json()["status"] == "duplicate"  # Stripe redelivering it later is harmless


@pytest.mark.parametrize("order", [(0, 1, 2), (0, 2, 1), (1, 0, 2), (1, 2, 0), (2, 0, 1), (2, 1, 0)])
def test_with_subscription_metadata_no_delivery_order_ever_produces_a_500(client, student, stripe_cfg, order):
    t0 = int(time.time()) - 60
    events = [
        s_evt("customer.subscription.created", s_sub(student["id"], status="incomplete"), created=t0),
        s_evt("invoice.paid", _inv_meta(student["id"]), created=t0 + 1),
        s_evt("customer.subscription.updated", s_sub(student["id"], status="active"), created=t0 + 2),
    ]
    for i in order:
        assert post_stripe(client, events[i]).status_code == 200  # no retry needed, whichever arrives first
    sub = sub_of(student["id"])
    assert (sub.status, sub.plan) == ("active", "PRO") and plan_of(client, student) == "PRO"


def test_invoice_without_the_metadata_path_still_fails_until_the_subscription_is_known(client, student, stripe_cfg):
    """No metadata on the invoice and no stored link: nothing identifies the user, so the old contract holds (500 -> Stripe retries -> 200)."""
    t0 = int(time.time()) - 60
    inv = s_evt("invoice.paid", _inv_meta(None, "parent"), created=t0 + 1)
    r = post_stripe(client, inv)
    assert r.status_code == 500
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(PaymentEvent).where(PaymentEvent.event_id == inv["id"]))
        assert row.status == "failed" and "cannot resolve user" in row.error
    assert post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"]), created=t0)).status_code == 200
    r = post_stripe(client, inv)  # Stripe's retry
    assert r.status_code == 200 and r.json()["outcome"] == "payment_recorded"
    assert plan_of(client, student) == "PRO"


def test_a_metadata_user_that_does_not_exist_is_not_trusted(client, student, stripe_cfg):
    ev = s_evt("invoice.paid", _inv_meta("00000000-0000-0000-0000-000000000000"), created=int(time.time()))
    assert post_stripe(client, ev).status_code == 500  # unresolved, retried
    assert sub_of(student["id"]).provider is None and plan_of(client, student) == "FREE"


def test_stored_links_win_over_the_metadata_hint(client, student, stripe_cfg):
    from tests.conftest import make_user

    other = make_user(client, "FREE")
    _activate(client, student)  # sub_1 / cus_1 belong to `student`
    ev = s_evt("invoice.paid", _inv_meta(other["id"], "parent", end=int(time.time()) + 60 * 86400), created=int(time.time()) + 5)  # metadata names someone else
    r = post_stripe(client, ev).json()
    assert r["outcome"] == "payment_recorded"
    assert sub_of(student["id"]).current_period_end > datetime.now(timezone.utc) + timedelta(days=55)  # applied to the linked owner
    assert sub_of(other["id"]).provider is None and plan_of(client, other) == "FREE"


def test_a_payment_failure_arriving_first_does_not_touch_an_unrelated_subscription_row(client, pro, stripe_cfg):
    """An admin-granted PRO user starts a Stripe subscription; a failed first invoice arriving early must not downgrade the granted access."""
    ev = s_evt("invoice.payment_failed", _inv_meta(pro["id"]), created=int(time.time()))
    r = post_stripe(client, ev)
    assert r.status_code == 200 and r.json()["outcome"] == "awaiting_subscription"
    sub = sub_of(pro["id"])
    assert (sub.status, sub.grace_until, sub.source) == ("active", None, "admin") and plan_of(client, pro) == "PRO"


def test_the_metadata_path_does_not_weaken_webhook_authentication(client, student, stripe_cfg):
    ev = s_evt("invoice.paid", _inv_meta(student["id"]))
    assert post_stripe(client, ev, sig=stripe_sig(body(ev), "whsec_" + "z" * 24)).status_code == 400  # wrong secret
    assert post_stripe(client, ev, t=int(time.time()) - 900).status_code == 400  # stale timestamp (replay window)
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(PaymentEvent).where(PaymentEvent.event_id == ev["id"])) == 0
    assert sub_of(student["id"]).provider is None


def test_invoice_user_hint_extraction_is_defensive():
    p = PROVIDERS["stripe"]
    now = datetime.now(timezone.utc)
    for bad in ("nope", ["x"], None, {"user_id": 123}, {"user_id": ""}, {}):
        inv = {"id": "in_x", "customer": "cus_x", "lines": {"data": [{"period": {}}]}, "parent": {"subscription_details": {"subscription": "sub_x", "metadata": bad}}}
        assert p.normalize(s_evt("invoice.paid", inv)).user_hint is None
    one_off = {"id": "in_z", "customer": "cus_x", "lines": {"data": [{"metadata": {"user_id": "u1"}}]}}  # no subscription: never a hint
    assert p.normalize(s_evt("invoice.paid", one_off)).user_hint is None
    assert p.normalize(s_evt("invoice.paid", _inv_meta("u-123"))).user_hint == "u-123" and now


# ----------------------------------------------------------------------------- Stripe sandbox readiness (configuration shapes, no network)


SANDBOX = dict(PAYMENT_PROVIDER="stripe", STRIPE_SECRET_KEY="sk_test_" + "a" * 24, STRIPE_WEBHOOK_SECRET="whsec_" + "b" * 24, STRIPE_PRICE_PRO="price_1PROxxxxxxxxxx", STRIPE_PRICE_PREMIUM="price_1PREMxxxxxxxxx")


def test_sandbox_shaped_credentials_are_recognised_as_test_mode_and_valid(monkeypatch):
    from app.core.config import Settings, stripe_config_problems

    for k, v in SANDBOX.items():
        monkeypatch.setattr(settings, k, v)
    p = PROVIDERS["stripe"]
    assert p.configured() and p.webhook_configured() and p.mode() == "test"
    assert (p.price_id("PRO"), p.price_id("PREMIUM")) == (SANDBOX["STRIPE_PRICE_PRO"], SANDBOX["STRIPE_PRICE_PREMIUM"])
    assert (p.plan_for_price(SANDBOX["STRIPE_PRICE_PRO"]), p.plan_for_price(SANDBOX["STRIPE_PRICE_PREMIUM"])) == ("PRO", "PREMIUM")
    assert stripe_config_problems(Settings(**SANDBOX)) == []
    monkeypatch.setattr(settings, "STRIPE_SECRET_KEY", "sk_live_" + "a" * 24)
    assert p.mode() == "live"


def test_sandbox_rehearsal_checkout_then_signed_webhooks_from_stripe(client, student, monkeypatch):
    """Everything up to (not including) the real network: the exact sequence Stripe sends after a test-card payment."""
    for k, v in {**SANDBOX, "FRONTEND_URL": "https://app.example.test"}.items():
        monkeypatch.setattr(settings, k, v)
    rec = Recorder("stripe")
    PaymentProvider.set_transport(httpx.MockTransport(rec))
    co = client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    assert co.status_code == 200 and co.json()["mode"] == "test" and co.json()["url"].startswith("https://checkout.stripe.com/")
    form = rec.form(next(r for r in rec.requests if r.url.path == "/v1/checkout/sessions"))
    assert form["mode"] == "subscription" and form["line_items[0][price]"] == SANDBOX["STRIPE_PRICE_PRO"] and form["client_reference_id"] == student["id"]
    assert next(r for r in rec.requests if r.url.path == "/v1/checkout/sessions").headers["Authorization"] == f"Bearer {SANDBOX['STRIPE_SECRET_KEY']}"
    assert plan_of(client, student) == "FREE"  # the redirect alone grants nothing
    t0 = int(time.time())
    sub = s_sub(student["id"], sid="sub_sbx", cust="cus_sbx")
    sub_incomplete = {**sub, "status": "incomplete"}
    payload_sig = lambda e: {"Stripe-Signature": stripe_sig(body(e), SANDBOX["STRIPE_WEBHOOK_SECRET"]), "Content-Type": "application/json"}  # noqa: E731
    for e in (
        s_evt("checkout.session.completed", {"id": "cs_test_1", "mode": "subscription", "customer": "cus_sbx", "subscription": "sub_sbx", "client_reference_id": student["id"]}, created=t0),
        s_evt("customer.subscription.created", sub_incomplete, created=t0),
        s_evt("invoice.paid", _invoice(iid="in_sbx", sub="sub_sbx"), created=t0 + 1),
        s_evt("customer.subscription.updated", sub, created=t0 + 1),
    ):
        assert client.post("/api/billing/webhook/stripe", content=body(e), headers=payload_sig(e)).status_code == 200
    assert plan_of(client, student) == "PRO" and sub_of(student["id"]).provider_subscription_id == "sub_sbx"
    bad = s_evt("customer.subscription.deleted", {**sub, "status": "canceled"})  # signed with a different secret: rejected, nothing changes
    assert client.post("/api/billing/webhook/stripe", content=body(bad), headers={"Stripe-Signature": stripe_sig(body(bad), "whsec_" + "z" * 24)}).status_code == 400
    assert plan_of(client, student) == "PRO"


def test_admin_overview_lists_missing_stripe_settings_by_name_only(client, admin, stripe_cfg, monkeypatch):
    ov = client.get("/api/admin/billing/overview", headers=admin["headers"]).json()
    assert ov["config_problems"] == []
    monkeypatch.setattr(settings, "STRIPE_PRICE_PREMIUM", "")
    monkeypatch.setattr(settings, "STRIPE_WEBHOOK_SECRET", "")
    raw = client.get("/api/admin/billing/overview", headers=admin["headers"]).text
    ov = json.loads(raw)
    assert any("STRIPE_PRICE_PREMIUM" in m for m in ov["config_problems"]) and any("STRIPE_WEBHOOK_SECRET" in m for m in ov["config_problems"])
    assert STRIPE_KEY not in raw and STRIPE_WH not in raw


def test_resubscribing_after_cancellation_replaces_the_old_subscription(client, student, stripe_cfg):
    _activate(client, student)
    post_stripe(client, s_evt("customer.subscription.deleted", s_sub(student["id"], status="canceled"), created=int(time.time()) + 5))
    assert plan_of(client, student) == "FREE"
    post_stripe(client, s_evt("customer.subscription.created", s_sub(student["id"], sid="sub_2", cust="cus_1", price=S_PREM), created=int(time.time()) + 10))
    sub = sub_of(student["id"])
    assert plan_of(client, student) == "PREMIUM" and sub.provider_subscription_id == "sub_2"
    # a late cancellation of the OLD subscription must not cancel the new one
    post_stripe(client, s_evt("customer.subscription.deleted", s_sub(student["id"], sid="sub_1", status="canceled"), created=int(time.time()) + 15))
    assert plan_of(client, student) == "PREMIUM"


def test_checkout_completed_links_the_customer_to_the_user(client, student, stripe_cfg):
    session = {"id": "cs_1", "mode": "subscription", "client_reference_id": student["id"], "customer": "cus_77", "subscription": "sub_77", "customer_details": {"email": "x@example.com"}}
    assert post_stripe(client, s_evt("checkout.session.completed", session)).json()["outcome"] == "customer_linked"
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(PaymentCustomer.user_id).where(PaymentCustomer.provider_customer_id == "cus_77")) == student["id"]
    assert plan_of(client, student) == "FREE"  # linking a customer grants nothing; the subscription event does


def test_a_customer_cannot_be_hijacked_by_another_user(client, student, pro, stripe_cfg):
    post_stripe(client, s_evt("checkout.session.completed", {"id": "cs_a", "mode": "subscription", "client_reference_id": student["id"], "customer": "cus_shared"}))
    r = post_stripe(client, s_evt("checkout.session.completed", {"id": "cs_b", "mode": "subscription", "client_reference_id": pro["id"], "customer": "cus_shared"}))
    assert r.status_code == 500  # conflict is surfaced, not silently re-linked
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(PaymentCustomer.user_id).where(PaymentCustomer.provider_customer_id == "cus_shared")) == student["id"]


def test_admin_grants_are_not_affected_by_missing_provider_data(client, premium):
    assert plan_of(client, premium) == "PREMIUM"  # source=admin rows keep working without any provider fields


def test_simulated_plan_switch_is_unavailable_when_a_real_provider_is_configured(client, student, stripe_cfg):
    assert client.post("/api/subscription/change", json={"plan": "PREMIUM"}, headers=student["headers"]).status_code == 501
    assert plan_of(client, student) == "FREE"
    assert client.get("/api/subscription", headers=student["headers"]).json()["payments_mode"] == "disabled"




# ============================================================================= Stripe: self-service calls


def _active_user(client, user):
    _activate(client, user)
    return user


def test_change_plan_uses_the_subscription_item_and_only_a_webhook_changes_the_plan(client, student, stripe_api):
    _active_user(client, student)
    r = client.post("/api/billing/change-plan", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert r.status_code == 200 and r.json()["pending_confirmation"] is True
    upd = [x for x in stripe_api.requests if x.method == "POST" and x.url.path == "/v1/subscriptions/sub_1"][0]
    f = stripe_api.form(upd)
    assert f["items[0][id]"] == "si_1" and f["items[0][price]"] == S_PREM and f["proration_behavior"] == "create_prorations"
    assert plan_of(client, student) == "PRO"  # unchanged until the provider confirms
    r = client.post("/api/billing/change-plan", json={"plan": "PRO"}, headers=student["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "same_plan"


def test_downgrade_is_not_prorated(client, student, stripe_api):
    _activate(client, student, plan_price=S_PREM, meta_plan="PREMIUM")
    client.post("/api/billing/change-plan", json={"plan": "PRO"}, headers=student["headers"])
    upd = [x for x in stripe_api.requests if x.method == "POST" and x.url.path == "/v1/subscriptions/sub_1"][0]
    assert stripe_api.form(upd)["proration_behavior"] == "none"


def test_cancel_and_resume_wire_format(client, student, stripe_api):
    _active_user(client, student)
    assert client.post("/api/billing/cancel", json={"at_period_end": True}, headers=student["headers"]).status_code == 200
    assert client.post("/api/billing/resume", headers=student["headers"]).status_code == 200
    posts = [stripe_api.form(x) for x in stripe_api.requests if x.method == "POST" and x.url.path == "/v1/subscriptions/sub_1"]
    assert posts[0] == {"cancel_at_period_end": "true"} and posts[1] == {"cancel_at_period_end": "false"}
    client.post("/api/billing/cancel", json={"at_period_end": False}, headers=student["headers"])
    assert any(x.method == "DELETE" and x.url.path == "/v1/subscriptions/sub_1" for x in stripe_api.requests)
    assert plan_of(client, student) == "PRO"  # still until the webhook says otherwise


def test_portal_session(client, student, stripe_api):
    assert client.post("/api/billing/portal", headers=student["headers"]).status_code == 409  # no billing account yet
    _active_user(client, student)
    r = client.post("/api/billing/portal", headers=student["headers"])
    assert r.status_code == 200 and r.json()["url"].startswith("https://billing.stripe.com/")
    assert stripe_api.form([x for x in stripe_api.requests if x.url.path == "/v1/billing_portal/sessions"][0])["customer"] == "cus_1"


def test_active_subscribers_cannot_start_a_second_checkout_and_past_due_is_sent_to_the_portal(client, student, stripe_api):
    _active_user(client, student)
    r = client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_subscribed"
    with dbsession.SessionLocal() as s:
        s.scalar(select(Subscription).where(Subscription.user_id == student["id"])).status = "past_due"
        s.commit()
    assert client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"]).json()["detail"]["code"] == "payment_issue"


def test_users_cannot_manage_subscriptions_that_are_not_theirs(client, student, pro, stripe_api):
    _active_user(client, student)
    for path, payload in (("/api/billing/change-plan", {"plan": "PREMIUM"}), ("/api/billing/cancel", {}), ("/api/billing/resume", {})):
        r = client.post(path, json=payload, headers=pro["headers"])  # `pro` has an admin-granted plan but no provider subscription
        assert r.status_code == 409 and r.json()["detail"]["code"] == "no_subscription"
    assert not [x for x in stripe_api.requests if x.url.path.startswith("/v1/subscriptions/")]


# ============================================================================= Paddle


def test_paddle_checkout_creates_a_transaction_in_the_sandbox(client, student, paddle_api):
    r = client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert r.status_code == 200 and r.json() == {"url": "https://pay.paddle.io/hsc_1", "provider": "paddle", "mode": "test", "plan": "PREMIUM"}
    cust = next(x for x in paddle_api.requests if x.url.path == "/customers")
    assert str(cust.url).startswith("https://sandbox-api.paddle.com/") and json.loads(cust.content)["custom_data"] == {"user_id": student["id"]}
    txn = next(x for x in paddle_api.requests if x.url.path == "/transactions")
    payload = json.loads(txn.content)
    assert payload["items"] == [{"price_id": P_PREM, "quantity": 1}] and payload["custom_data"] == {"user_id": student["id"], "plan": "PREMIUM"} and payload["customer_id"] == "ctm_1"
    assert txn.headers["authorization"] == f"Bearer {PADDLE_KEY}" and PADDLE_KEY not in r.text
    assert plan_of(client, student) == "FREE"


def test_paddle_production_environment_uses_the_live_api_host(client, student, paddle_api, monkeypatch):
    monkeypatch.setattr(settings, "PADDLE_ENVIRONMENT", "production")
    assert PROVIDERS["paddle"].mode() == "live"
    client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    assert all(str(x.url).startswith("https://api.paddle.com/") for x in paddle_api.requests)


def test_paddle_subscription_lifecycle(client, student, paddle_cfg):
    now = datetime.now(timezone.utc)
    assert post_paddle(client, p_evt("subscription.created", p_sub(student["id"], status="active"), occurred=now)).status_code == 200
    assert plan_of(client, student) == "PRO" and sub_of(student["id"]).provider == "paddle"
    post_paddle(client, p_evt("subscription.updated", p_sub(student["id"], price=P_PREM), occurred=now + timedelta(seconds=5)))
    assert plan_of(client, student) == "PREMIUM"
    post_paddle(client, p_evt("subscription.updated", p_sub(student["id"], price=P_PREM, cancel_scheduled=True), occurred=now + timedelta(seconds=10)))
    b = client.get("/api/subscription", headers=student["headers"]).json()["billing"]
    assert b["cancel_at_period_end"] is True and plan_of(client, student) == "PREMIUM"
    post_paddle(client, p_evt("subscription.updated", p_sub(student["id"], price=P_PREM, cancel_scheduled=False), occurred=now + timedelta(seconds=12)))  # resumed
    assert sub_of(student["id"]).cancel_at_period_end is False
    post_paddle(client, p_evt("transaction.payment_failed", {"id": "txn_f", "subscription_id": "sub_p1", "customer_id": "ctm_1"}, occurred=now + timedelta(seconds=15)))
    assert sub_of(student["id"]).status == "past_due" and plan_of(client, student) == "PREMIUM"
    post_paddle(client, p_evt("subscription.canceled", p_sub(student["id"], price=P_PREM, status="canceled"), occurred=now + timedelta(seconds=20)))
    assert plan_of(client, student) == "FREE"


def test_paddle_refund_adjustment_and_duplicate_delivery(client, student, paddle_cfg):
    now = datetime.now(timezone.utc)
    post_paddle(client, p_evt("subscription.activated", p_sub(student["id"]), occurred=now))
    partial = p_evt("adjustment.created", {"id": "adj_1", "action": "refund", "type": "partial", "status": "approved", "subscription_id": "sub_p1", "customer_id": "ctm_1"}, occurred=now + timedelta(seconds=5))
    assert post_paddle(client, partial).json()["status"] == "processed" and plan_of(client, student) == "PRO"
    full = p_evt("adjustment.created", {"id": "adj_2", "action": "refund", "type": "full", "status": "approved", "subscription_id": "sub_p1", "customer_id": "ctm_1"}, eid="evt_adj_full", occurred=now + timedelta(seconds=10))
    assert post_paddle(client, full).status_code == 200 and plan_of(client, student) == "FREE"
    assert post_paddle(client, full).json()["status"] == "duplicate"
    pending = p_evt("adjustment.created", {"id": "adj_3", "action": "refund", "type": "full", "status": "pending_approval", "subscription_id": "sub_p1", "customer_id": "ctm_1"})
    assert post_paddle(client, pending).json()["status"] == "ignored"


@pytest.mark.parametrize("case", ["tampered", "wrong_secret", "stale", "no_header", "rotated_ok"])
def test_paddle_webhook_signature_rules(client, student, paddle_cfg, case):
    ev = p_evt("subscription.created", p_sub(student["id"]))
    payload = body(ev)
    ts = int(time.time())
    headers = {"Content-Type": "application/json", "Paddle-Signature": paddle_sig(payload, ts=ts)}
    if case == "tampered":
        payload = payload.replace(b'"active"', b'"trialing"')
    elif case == "wrong_secret":
        headers["Paddle-Signature"] = paddle_sig(payload, secret="attacker", ts=ts)
    elif case == "stale":
        headers["Paddle-Signature"] = paddle_sig(payload, ts=ts - 3600)
    elif case == "no_header":
        del headers["Paddle-Signature"]
    elif case == "rotated_ok":
        good = paddle_sig(payload, ts=ts).split("h1=")[1]
        headers["Paddle-Signature"] = f"ts={ts};h1={'a' * 64};h1={good}"
    r = client.post("/api/billing/webhook/paddle", content=payload, headers=headers)
    if case == "rotated_ok":
        assert r.status_code == 200 and plan_of(client, student) == "PRO"
    else:
        assert r.status_code == 400 and plan_of(client, student) == "FREE"


def test_paddle_cancel_resume_and_portal_wire_format(client, student, paddle_api):
    post_paddle(client, p_evt("subscription.created", p_sub(student["id"])))
    assert client.post("/api/billing/cancel", json={"at_period_end": True}, headers=student["headers"]).status_code == 200
    assert client.post("/api/billing/resume", headers=student["headers"]).status_code == 200
    calls = [(x.method, x.url.path, json.loads(x.content) if x.content else None) for x in paddle_api.requests]
    assert ("POST", "/subscriptions/sub_p1/cancel", {"effective_from": "next_billing_period"}) in calls
    assert ("PATCH", "/subscriptions/sub_p1", {"scheduled_change": None}) in calls
    client.post("/api/billing/change-plan", json={"plan": "PREMIUM"}, headers=student["headers"])
    patch = [json.loads(x.content) for x in paddle_api.requests if x.method == "PATCH" and x.content and "items" in x.content.decode()][0]
    assert patch["items"] == [{"price_id": P_PREM, "quantity": 1}] and patch["proration_billing_mode"] == "prorated_immediately"
    assert client.post("/api/billing/portal", headers=student["headers"]).json()["url"].startswith("https://customer-portal.paddle.com/")


def test_one_provider_is_active_at_a_time_and_the_other_webhook_route_stays_verified(client, student, stripe_cfg, monkeypatch):
    monkeypatch.setattr(settings, "PADDLE_WEBHOOK_SECRET", "")
    payload = body(p_evt("subscription.created", p_sub(student["id"])))
    assert client.post("/api/billing/webhook/paddle", content=payload, headers={"Paddle-Signature": paddle_sig(payload)}).status_code == 503
    assert plan_of(client, student) == "FREE"


# ============================================================================= admin visibility


def test_admin_can_list_failed_events_and_reprocess_them(client, admin, student, stripe_cfg):
    ev = s_evt("customer.subscription.created", s_sub(student["id"], sid="sub_re", cust="cus_re"), eid="evt_reprocess")
    with dbsession.SessionLocal() as s:  # the user does not exist yet at delivery time: simulate a failed event, then fix and reprocess
        s.add(PaymentEvent(provider="stripe", event_id="evt_reprocess", event_type=ev["type"], payload=ev, status="failed", error="cannot resolve user", occurred_at=datetime.now(timezone.utc)))
        s.commit()
    lst = client.get("/api/admin/billing/events", params={"status": "failed"}, headers=admin["headers"]).json()
    row = next(e for e in lst["items"] if e["event_id"] == "evt_reprocess")
    assert row["status"] == "failed" and "payload" not in row
    assert client.post(f"/api/admin/billing/events/{row['id']}/reprocess", headers=admin["headers"]).json()["status"] == "processed"
    assert plan_of(client, student) == "PRO"
    ov = client.get("/api/admin/billing/overview", headers=admin["headers"]).json()
    assert ov["active_provider"] == "stripe" and ov["providers"]["stripe"]["configured"] is True and STRIPE_KEY not in json.dumps(ov)
    assert client.get("/api/admin/billing/events", headers=student["headers"]).status_code == 403
    assert client.post(f"/api/admin/billing/events/{row['id']}/reprocess", headers=student["headers"]).status_code == 403


def test_payment_customer_and_event_tables_hold_no_card_data():
    cols = {c.name for t in (PaymentCustomer.__table__, PaymentEvent.__table__, Subscription.__table__) for c in t.columns}
    assert not {"card_number", "cvv", "cvc", "pan", "card", "expiry", "iban", "bank_account"} & cols
