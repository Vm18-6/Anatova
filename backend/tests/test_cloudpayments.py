"""CloudPayments: checkout request construction (Orders/"Pay by Link" API), webhook signature verification, the per-notification-
type routing, idempotency, the subscription lifecycle and its effect on entitlements, and the documented places where
CloudPayments' behaviour genuinely differs from Stripe/Paddle (see docs/PAYMENTS.md "CloudPayments").

The provider HTTP API is replaced by httpx.MockTransport and webhook signatures are produced with CloudPayments' documented
algorithm (base64 HMAC-SHA256 over the raw body, Content-HMAC header), so this proves OUR side (request construction,
verification, state machine, entitlements) exactly like tests/test_payments.py does for Stripe/Paddle. No real CloudPayments
API call is made anywhere in this file: no CloudPayments credentials were provided (see docs/PAYMENTS.md verification status).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode

import httpx
import pytest
from sqlalchemy import delete, select, update

from app.core.config import cloudpayments_config_problems, settings
from app.db import session as dbsession
from app.db.models import PaymentCustomer, PaymentEvent, Subscription
from app.payments import PROVIDERS
from app.payments.base import BillingError, PaymentProvider

CP_PUBLIC = "pk_test_TESTPUBLIC0123456789"
CP_SECRET = "TESTSECRET_cp_0123456789abcdefABCDEF"
CP_PRO, CP_PREM = "990.00", "1990.00"


# ----------------------------------------------------------------------------- helpers


def now_str(offset_seconds: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)).strftime("%Y-%m-%d %H:%M:%S")


def cp_sig(payload: bytes, secret: str = CP_SECRET) -> str:
    return base64.b64encode(hmac.new(secret.encode(), payload, hashlib.sha256).digest()).decode()


def cp_pay(uid: str, *, txn: str = "1001", amount: str = CP_PRO, currency: str = "RUB", sub_id: str | None = None, dt_offset: int = 0) -> dict:
    d = {"TransactionId": txn, "Amount": amount, "Currency": currency, "AccountId": uid, "InvoiceId": uid, "DateTime": now_str(dt_offset), "TestMode": "1"}
    if sub_id:
        d["SubscriptionId"] = sub_id
    return d


def cp_fail(uid: str, *, txn: str = "2001", sub_id: str | None = None, dt_offset: int = 0) -> dict:
    d = {"TransactionId": txn, "Amount": CP_PRO, "Currency": "RUB", "AccountId": uid, "InvoiceId": uid, "Reason": "InsufficientFunds", "ReasonCode": "5051", "DateTime": now_str(dt_offset)}
    if sub_id:
        d["SubscriptionId"] = sub_id
    return d


def cp_check(uid: str, *, txn: str = "3001", amount: str = CP_PRO, currency: str = "RUB") -> dict:
    return {"TransactionId": txn, "Amount": amount, "Currency": currency, "AccountId": uid, "InvoiceId": uid, "DateTime": now_str(), "TestMode": "1"}


def cp_confirm(uid: str, *, txn: str = "4001", amount: str = CP_PRO) -> dict:
    return {"TransactionId": txn, "Amount": amount, "Currency": "RUB", "AccountId": uid, "InvoiceId": uid, "DateTime": now_str()}


def cp_cancel(uid: str, *, txn: str = "5001") -> dict:
    return {"TransactionId": txn, "AccountId": uid, "InvoiceId": uid, "DateTime": now_str()}


def cp_refund(uid: str, *, txn: str = "1001", amount: str = CP_PRO, sub_id: str | None = None) -> dict:
    d = {"TransactionId": txn, "Amount": amount, "Currency": "RUB", "AccountId": uid, "InvoiceId": uid, "DateTime": now_str()}
    if sub_id:
        d["SubscriptionId"] = sub_id
    return d


def cp_recurrent(uid: str, *, sub_id: str = "sub_cp1", status: str = "Active", amount: str = CP_PRO, next_date: str | None = None, txn: str = "9001") -> dict:
    d = {"TransactionId": txn, "AccountId": uid, "InvoiceId": uid, "SubscriptionId": sub_id, "Status": status, "Amount": amount, "Currency": "RUB", "DateTime": now_str()}
    if next_date:
        d["NextTransactionDate"] = next_date
    return d


def post_cp(client, notification: str, fields: dict, *, sig: str | None = None, payload: bytes | None = None, content_type: str = "application/x-www-form-urlencoded"):
    body = payload if payload is not None else urlencode(fields).encode()
    headers = {"Content-HMAC": sig if sig is not None else cp_sig(body), "Content-Type": content_type}
    return client.post(f"/api/billing/webhook/cloudpayments/{notification}", content=body, headers=headers)


def sub_of(uid: str) -> Subscription:
    with dbsession.SessionLocal() as s:
        return s.scalar(select(Subscription).where(Subscription.user_id == uid))


def plan_of(client, user) -> str:
    return client.get("/api/auth/me", headers=user["headers"]).json()["entitlements"]["plan"]


@pytest.fixture(autouse=True)
def _clean_cp_tables():
    """Provider ids are globally unique in reality; tests reuse fixed ids, so start every test from a clean billing state."""
    with dbsession.SessionLocal() as s:
        s.execute(delete(PaymentEvent))
        s.execute(delete(PaymentCustomer))
        s.execute(update(Subscription).where(Subscription.provider.is_not(None)).values(provider=None, provider_subscription_id=None, provider_customer_id=None))
        s.commit()
    yield
    PaymentProvider.set_transport(None)


@pytest.fixture
def cp_cfg(monkeypatch):
    for k, v in dict(PAYMENT_PROVIDER="cloudpayments", CLOUDPAYMENTS_PUBLIC_ID=CP_PUBLIC, CLOUDPAYMENTS_API_SECRET=CP_SECRET,
                     CLOUDPAYMENTS_PRICE_PRO=CP_PRO, CLOUDPAYMENTS_PRICE_PREMIUM=CP_PREM, CLOUDPAYMENTS_CURRENCY="RUB",
                     CLOUDPAYMENTS_TEST_MODE=True, FRONTEND_URL="https://app.example.test", BILLING_GRACE_DAYS=7,
                     BILLING_PERIOD_SLACK_DAYS=2, REFUND_REVOKES_ACCESS=True).items():
        monkeypatch.setattr(settings, k, v)


class CPRecorder:
    """Records provider API requests and answers like the real CloudPayments API would."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def __call__(self, r: httpx.Request) -> httpx.Response:
        self.requests.append(r)
        path = r.url.path
        if path == "/orders/create":
            return httpx.Response(200, json={"Success": True, "Model": {"Id": "ord_1", "Number": 1, "Url": "https://payform.cloudpayments.ru/6/ord_1"}})
        if path == "/subscriptions/update":
            return httpx.Response(200, json={"Success": True, "Model": {"Id": "sub_cp1", "Status": "Active"}})
        if path == "/subscriptions/cancel":
            return httpx.Response(200, json={"Success": True})
        return httpx.Response(200, json={"Success": False, "Message": "unexpected request"})

    def body_of(self, r: httpx.Request) -> dict:
        return json.loads(r.content.decode())


@pytest.fixture
def cp_api(cp_cfg):
    rec = CPRecorder()
    PaymentProvider.set_transport(httpx.MockTransport(rec))
    return rec


def _activate(client, user, *, amount=CP_PRO, sub_id="sub_cp1") -> None:
    assert post_cp(client, "Recurrent", cp_recurrent(user["id"], sub_id=sub_id, amount=amount)).status_code == 200


# ============================================================================= checkout (request construction)


def test_cloudpayments_checkout_creates_a_hosted_order_and_grants_nothing(client, student, cp_api):
    r = client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["url"] == "https://payform.cloudpayments.ru/6/ord_1" and out["provider"] == "cloudpayments"
    req = next(x for x in cp_api.requests if x.url.path == "/orders/create")
    body = cp_api.body_of(req)
    assert body["Amount"] == "990.00" and body["Currency"] == "RUB" and body["AccountId"] == student["id"] and body["InvoiceId"] == student["id"]
    assert body["SubscriptionBehavior"] == "CreateMonthly"
    assert body["SuccessRedirectUrl"] == "https://app.example.test/subscription?checkout=success" and body["FailRedirectUrl"].endswith("checkout=cancelled")
    assert req.headers["authorization"].startswith("Basic ")  # HTTP Basic auth (PublicId/ApiSecret), not a bearer token
    assert CP_SECRET not in r.text and CP_PUBLIC not in r.text
    assert plan_of(client, student) == "FREE"  # a hosted-page URL is not proof of payment


def test_cloudpayments_customer_requires_no_api_call(client, student, cp_api):
    """CloudPayments has no customer object: AccountId (= user_id) plays that role, so create_customer() makes no HTTP
    request at all (unlike Stripe/Paddle, whose create_customer() does), even though the same PaymentCustomer bookkeeping
    row still gets created and reused, exactly as it does for Stripe/Paddle (see test_stripe_customer_is_created_once_and_reused)."""
    client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert not any(x.url.path == "/customers" for x in cp_api.requests)  # no request of any kind was needed
    with dbsession.SessionLocal() as s:
        rows = s.scalars(select(PaymentCustomer).where(PaymentCustomer.user_id == student["id"], PaymentCustomer.provider == "cloudpayments")).all()
        assert len(rows) == 1 and rows[0].provider_customer_id == student["id"]


def test_config_endpoint_reports_cloudpayments_and_leaks_no_secret(client, student, cp_cfg):
    c = client.get("/api/billing/config", headers=student["headers"]).json()
    assert c == {"provider": "cloudpayments", "enabled": True, "mode": "test", "webhook_ready": True, "simulated": False}
    assert CP_SECRET not in json.dumps(c) and CP_PUBLIC not in json.dumps(c)


# ============================================================================= webhook authentication


def test_webhook_rejects_missing_tampered_or_wrongly_signed_requests(client, student, cp_cfg):
    fields = cp_pay(student["id"])
    body = urlencode(fields).encode()
    assert post_cp(client, "Pay", fields, sig="").status_code == 400
    assert post_cp(client, "Pay", fields, sig=cp_sig(body, secret="wrong-secret")).status_code == 400
    assert post_cp(client, "Pay", fields, payload=body + b"&tampered=1", sig=cp_sig(body)).status_code == 400  # signature no longer matches the (modified) body
    with dbsession.SessionLocal() as s:
        assert s.query(PaymentEvent).count() == 0  # no event record from any rejected delivery


def test_webhook_accepts_a_correctly_signed_request_and_accepts_json_bodies_too(client, student, cp_cfg):
    fields = cp_pay(student["id"], txn="json1")
    body = json.dumps(fields).encode()
    r = post_cp(client, "Pay", fields, payload=body, sig=cp_sig(body), content_type="application/json")
    assert r.status_code == 200 and r.json() == {"code": 0}


def test_webhook_is_refused_when_the_api_secret_is_not_configured(client, student, cp_cfg, monkeypatch):
    monkeypatch.setattr(settings, "CLOUDPAYMENTS_API_SECRET", "")
    assert post_cp(client, "Pay", cp_pay(student["id"])).status_code == 503


def test_unknown_provider_and_oversized_payload(client, cp_cfg):
    assert client.post("/api/billing/webhook/unknownprovider/Pay", content=b"{}").status_code == 404
    huge = urlencode(cp_pay("x")) + "&pad=" + "a" * 1_000_100
    assert post_cp(client, "Pay", {}, payload=huge.encode()).status_code == 413


# ============================================================================= Check: pre-payment validation (no state mutation)


def test_check_accepts_a_known_account_and_a_matching_plan_amount(client, student, cp_cfg):
    r = post_cp(client, "Check", cp_check(student["id"], amount=CP_PRO))
    assert r.status_code == 200 and r.json() == {"code": 0}
    with dbsession.SessionLocal() as s:
        assert s.query(PaymentEvent).count() == 0  # a Check is a pre-payment probe: nothing is stored for it


def test_check_rejects_an_account_that_is_not_a_known_user(client, cp_cfg):
    r = post_cp(client, "Check", cp_check("not-a-real-user-id", amount=CP_PRO))
    assert r.status_code == 200 and r.json() == {"code": 11}  # INVALID_ACCOUNT_ID


def test_check_rejects_an_amount_that_matches_no_configured_plan(client, student, cp_cfg):
    r = post_cp(client, "Check", cp_check(student["id"], amount="1.23"))
    assert r.status_code == 200 and r.json() == {"code": 12}  # INVALID_AMOUNT


def test_check_rejects_a_currency_that_does_not_match_the_configured_currency(client, student, cp_cfg):
    r = post_cp(client, "Check", cp_check(student["id"], amount=CP_PRO, currency="USD"))
    assert r.json() == {"code": 12}


# ============================================================================= subscription lifecycle -> entitlements


def test_recurrent_active_grants_the_plan_from_the_amount(client, student, cp_cfg):
    r = post_cp(client, "Recurrent", cp_recurrent(student["id"], amount=CP_PRO))
    assert r.status_code == 200 and r.json() == {"code": 0}
    assert plan_of(client, student) == "PRO"
    sub = sub_of(student["id"])
    assert sub.provider == "cloudpayments" and sub.provider_subscription_id == "sub_cp1" and sub.status == "active"


def test_recurrent_premium_amount_grants_premium(client, student, cp_cfg):
    post_cp(client, "Recurrent", cp_recurrent(student["id"], amount=CP_PREM))
    assert plan_of(client, student) == "PREMIUM"


def test_recurrent_cancelled_revokes_access_immediately_no_grace_period(client, student, cp_cfg):
    """Documents the real CloudPayments/Stripe difference: cancellation has no 'at period end' concept here."""
    _activate(client, student)
    post_cp(client, "Recurrent", cp_recurrent(student["id"], status="Cancelled", txn="9002"))
    assert plan_of(client, student) == "FREE"
    assert sub_of(student["id"]).cancel_at_period_end is False  # never scheduled: it was never a "will cancel later" state


def test_pay_before_recurrent_is_acknowledged_and_ignored_then_recurrent_still_activates(client, student, cp_cfg):
    """AccountId resolves the user directly on every CloudPayments notification, so - unlike Stripe - no metadata-hint
    fallback is needed; but a Pay for a subscription that ANATOVA has not recorded yet (Recurrent has not arrived) still
    has nothing to attach to, exactly like Stripe's symmetric case."""
    r = post_cp(client, "Pay", cp_pay(student["id"], sub_id="sub_cp1"))
    assert r.status_code == 200 and r.json()["code"] == 0
    before = sub_of(student["id"])
    assert before is not None and before.provider is None and before.plan == "FREE"  # the default row every registration creates, still unlinked
    post_cp(client, "Recurrent", cp_recurrent(student["id"]))
    assert plan_of(client, student) == "PRO"


def test_recurrent_then_pay_records_the_payment_without_changing_the_plan(client, student, cp_cfg):
    _activate(client, student)
    r = post_cp(client, "Pay", cp_pay(student["id"], sub_id="sub_cp1", txn="1002"))
    assert r.status_code == 200 and r.json() == {"code": 0}  # CloudPayments' own reply contract: {"code": N}, not {"outcome": ...}
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(PaymentEvent).where(PaymentEvent.provider == "cloudpayments", PaymentEvent.event_id == "Pay:1002"))
        assert row is not None and row.outcome == "payment_recorded"
    assert plan_of(client, student) == "PRO"


def test_duplicate_pay_notification_is_processed_once(client, student, cp_cfg):
    _activate(client, student)
    fields = cp_pay(student["id"], sub_id="sub_cp1", txn="dup1")
    first = post_cp(client, "Pay", fields)
    second = post_cp(client, "Pay", fields)
    assert first.status_code == 200 and second.status_code == 200
    with dbsession.SessionLocal() as s:
        assert s.query(PaymentEvent).filter_by(provider="cloudpayments", event_id="Pay:dup1").count() == 1


def test_fail_notification_starts_the_grace_window_then_removes_access(client, student, cp_cfg):
    _activate(client, student)
    post_cp(client, "Fail", cp_fail(student["id"], sub_id="sub_cp1"))
    sub = sub_of(student["id"])
    assert sub.status == "past_due" and sub.grace_until > datetime.now(timezone.utc) + timedelta(days=6)
    assert plan_of(client, student) == "PRO"  # grace period
    with dbsession.SessionLocal() as s:
        s.scalar(select(Subscription).where(Subscription.user_id == student["id"])).grace_until = datetime.now(timezone.utc) - timedelta(minutes=1)
        s.commit()
    assert plan_of(client, student) == "FREE"  # grace expired
    post_cp(client, "Pay", cp_pay(student["id"], sub_id="sub_cp1", txn="retry1"))
    assert sub_of(student["id"]).status == "active" and plan_of(client, student) == "PRO"  # the retry succeeded


def test_confirm_notification_is_treated_as_a_successful_payment(client, student, cp_cfg):
    """ANATOVA's own checkout never requests DMS (RequireConfirmation), so Confirm only fires for a transaction started
    outside ANATOVA's flow; it is still handled (not silently dropped) exactly like a Pay."""
    _activate(client, student)
    r = post_cp(client, "Confirm", cp_confirm(student["id"]))
    assert r.status_code == 200 and r.json() == {"code": 0}


def test_cancel_notification_voids_an_authorization_and_changes_nothing(client, student, cp_cfg):
    """DMS authorization voided before capture: no money was ever taken and no subscription/entitlement was ever granted
    for it, so this is acknowledged without mutating any state (it is not a refund)."""
    r = post_cp(client, "Cancel", cp_cancel(student["id"]))
    assert r.status_code == 200 and r.json() == {"code": 0}
    sub = sub_of(student["id"])
    assert sub is not None and sub.provider is None and sub.plan == "FREE"  # the default row, still untouched


def test_refund_is_recorded_but_never_auto_revokes_access(client, student, cp_cfg):
    """Documents the real CloudPayments limitation: the Refund notification carries only the refunded Amount, with no
    paired 'original transaction amount' or full/partial flag (unlike Stripe/Paddle), so ANATOVA cannot safely infer a
    full refund from it and only records the event; REFUND_REVOKES_ACCESS therefore has no effect for this provider."""
    _activate(client, student)
    r = post_cp(client, "Refund", cp_refund(student["id"], amount=CP_PRO, sub_id="sub_cp1"))
    assert r.status_code == 200 and r.json() == {"code": 0}
    assert plan_of(client, student) == "PRO"  # not revoked, even though the refunded amount equals the full price
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(PaymentEvent).where(PaymentEvent.provider == "cloudpayments", PaymentEvent.event_id == "Refund:1001"))
        assert row is not None and row.outcome == "refund_recorded"


# ============================================================================= capability-flag adaptations (documented mismatches)


def test_cancel_is_immediate_and_resume_is_refused(client, student, cp_api):
    _activate(client, student)
    r = client.post("/api/billing/cancel", json={"at_period_end": True}, headers=student["headers"])
    assert r.status_code == 200
    cancel_req = next(x for x in cp_api.requests if x.url.path == "/subscriptions/cancel")
    assert cp_api.body_of(cancel_req) == {"Id": "sub_cp1"}  # at_period_end has no effect: CloudPayments cancellation is always immediate
    r = client.post("/api/billing/resume", headers=student["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "resume_not_supported"


def test_portal_is_not_offered_for_cloudpayments_subscribers(client, student, cp_api):
    _activate(client, student)
    assert client.get("/api/subscription", headers=student["headers"]).json()["billing"]["manageable"] is False
    r = client.post("/api/billing/portal", headers=student["headers"])
    assert r.status_code == 501 and r.json()["detail"]["code"] == "portal_not_supported"


def test_change_plan_is_confirmed_synchronously_from_the_api_response_not_a_webhook(client, student, cp_api):
    _activate(client, student, amount=CP_PRO)
    r = client.post("/api/billing/change-plan", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert r.status_code == 200 and r.json()["pending_confirmation"] is False  # unlike Stripe/Paddle: no webhook needed
    upd = next(x for x in cp_api.requests if x.url.path == "/subscriptions/update")
    assert cp_api.body_of(upd) == {"Id": "sub_cp1", "Amount": "1990.00"}
    assert plan_of(client, student) == "PREMIUM"  # applied immediately


def test_active_subscribers_cannot_start_a_second_checkout(client, student, cp_api):
    _activate(client, student)
    r = client.post("/api/billing/checkout", json={"plan": "PREMIUM"}, headers=student["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "already_subscribed"


def test_provider_error_messages_never_leak_credentials(client, student, cp_cfg):
    PaymentProvider.set_transport(httpx.MockTransport(lambda r: httpx.Response(401, json={"Success": False, "Message": f"bad auth for {CP_SECRET}"})))
    r = client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"])
    assert r.status_code >= 400 and CP_SECRET not in r.text


# ============================================================================= start-up configuration validation


def test_config_problems_report_missing_settings_by_name_only(monkeypatch):
    for k, v in dict(CLOUDPAYMENTS_PUBLIC_ID="", CLOUDPAYMENTS_API_SECRET="", CLOUDPAYMENTS_PRICE_PRO="", CLOUDPAYMENTS_PRICE_PREMIUM="").items():
        monkeypatch.setattr(settings, k, v)
    problems = cloudpayments_config_problems(settings)
    assert any("CLOUDPAYMENTS_PUBLIC_ID" in p for p in problems)
    assert any("CLOUDPAYMENTS_API_SECRET" in p for p in problems)
    assert any("CLOUDPAYMENTS_PRICE_PRO" in p for p in problems)
    assert any("CLOUDPAYMENTS_PRICE_PREMIUM" in p for p in problems)
    assert not any(CP_SECRET in p or CP_PUBLIC in p for p in problems)


def test_config_problems_reject_malformed_amounts_and_identical_prices(monkeypatch):
    monkeypatch.setattr(settings, "CLOUDPAYMENTS_PUBLIC_ID", CP_PUBLIC)
    monkeypatch.setattr(settings, "CLOUDPAYMENTS_API_SECRET", CP_SECRET)
    monkeypatch.setattr(settings, "CLOUDPAYMENTS_PRICE_PRO", "not-a-number")
    monkeypatch.setattr(settings, "CLOUDPAYMENTS_PRICE_PREMIUM", CP_PRO)
    problems = cloudpayments_config_problems(settings)
    assert any("CLOUDPAYMENTS_PRICE_PRO" in p and "malformed" in p for p in problems)
    monkeypatch.setattr(settings, "CLOUDPAYMENTS_PRICE_PRO", CP_PRO)
    problems = cloudpayments_config_problems(settings)
    assert any("different amounts" in p for p in problems)


def test_provider_is_registered_and_stripe_paddle_are_unaffected():
    assert "cloudpayments" in PROVIDERS
    stripe, paddle = PROVIDERS["stripe"], PROVIDERS["paddle"]
    assert stripe.supports_portal is True and stripe.supports_resume is True and stripe.supports_scheduled_cancellation is True
    assert paddle.supports_portal is True and paddle.supports_resume is True and paddle.supports_scheduled_cancellation is True
    assert stripe.confirms_plan_change_synchronously is False and paddle.confirms_plan_change_synchronously is False
    cp = PROVIDERS["cloudpayments"]
    assert cp.supports_portal is False and cp.supports_resume is False and cp.supports_scheduled_cancellation is False and cp.confirms_plan_change_synchronously is True


def test_create_portal_raises_a_clear_billing_error_directly():
    with pytest.raises(BillingError) as exc:
        PROVIDERS["cloudpayments"].create_portal(customer_id="u1", return_url="https://app.example.test/subscription")
    assert exc.value.code == "portal_not_supported"


def test_webhook_signature_helper_matches_the_documented_algorithm():
    """base64(HMAC-SHA256(raw_body, api_secret)) over the Content-HMAC header, per CloudPayments' own reference implementation."""
    secret, body = "s3cr3t", b"TransactionId=1&Amount=990.00"
    expected = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    assert cp_sig(body, secret=secret) == expected
    assert dict(parse_qsl(body.decode())) == {"TransactionId": "1", "Amount": "990.00"}
