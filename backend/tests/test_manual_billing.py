"""Manual billing (the only way to buy a plan): user requests, admin review/activation/rejection, entitlement effects,
security and audit trail. There is no payment processor and no provider API call anywhere."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.core.config import settings

from app.db import session as dbsession
from app.db.models import AuditLog, ManualSubscriptionRequest, Subscription


@pytest.fixture(autouse=True)
def billing_contacts(monkeypatch):
    monkeypatch.setattr(settings, "MANUAL_BILLING_TELEGRAM_URL", "https://t.me/anatova_test")
    monkeypatch.setattr(settings, "MANUAL_BILLING_WHATSAPP_URL", "https://wa.me/15550100000")
    monkeypatch.setattr(settings, "MANUAL_BILLING_EMAIL", "billing@example.test")


def sub_of(uid: str) -> Subscription:
    with dbsession.SessionLocal() as s:
        return s.scalar(select(Subscription).where(Subscription.user_id == uid))


def plan_of(client, user) -> str:
    return client.get("/api/auth/me", headers=user["headers"]).json()["entitlements"]["plan"]


def req_row(rid: str) -> ManualSubscriptionRequest:
    with dbsession.SessionLocal() as s:
        return s.get(ManualSubscriptionRequest, rid)


# ============================================================================= user: create a request


def test_create_manual_pro_request(client, student):
    r = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "telegram", "message": "hi"}, headers=student["headers"])
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["plan"] == "PRO" and out["status"] == "pending" and out["contact_channel"] == "telegram"
    assert "admin_note" not in out and "payment_reference" not in out and "reviewed_by" not in out  # never exposed to the user


def test_create_manual_premium_request(client, student):
    r = client.post("/api/billing/manual/request", json={"plan": "PREMIUM", "preferred_contact": "whatsapp", "message": ""}, headers=student["headers"])
    assert r.status_code == 201 and r.json()["plan"] == "PREMIUM"


def test_invalid_plan_is_rejected(client, student):
    assert client.post("/api/billing/manual/request", json={"plan": "FREE", "preferred_contact": "email"}, headers=student["headers"]).status_code == 422
    assert client.post("/api/billing/manual/request", json={"plan": "ENTERPRISE", "preferred_contact": "email"}, headers=student["headers"]).status_code == 422


def test_invalid_contact_channel_is_rejected(client, student):
    r = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "carrier_pigeon"}, headers=student["headers"])
    assert r.status_code == 422


def test_duplicate_pending_request_for_the_same_plan_is_prevented(client, student):
    client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"])
    r = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "request_pending"
    with dbsession.SessionLocal() as s:
        assert s.query(ManualSubscriptionRequest).filter_by(user_id=student["id"], requested_plan="PRO").count() == 1


def test_unauthenticated_request_is_rejected(client):
    assert client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}).status_code == 401


def test_a_user_only_ever_sees_their_own_request_state(client, student, pro):
    client.post("/api/billing/manual/request", json={"plan": "PREMIUM", "preferred_contact": "email"}, headers=student["headers"])
    mine = client.get("/api/subscription", headers=student["headers"]).json()["manual_request"]
    assert mine is not None and mine["plan"] == "PREMIUM"
    other = client.get("/api/subscription", headers=pro["headers"]).json()["manual_request"]
    assert other is None  # a different user, who never filed a request, sees nothing - there is no by-id endpoint for users to probe with


def test_manual_billing_config_lists_only_configured_channels(client, student, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "MANUAL_BILLING_WHATSAPP_URL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_EMAIL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_TELEGRAM_URL", "https://t.me/anatova_billing")
    monkeypatch.setattr(settings, "MANUAL_BILLING_WHATSAPP_URL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_EMAIL", "billing@example.test")
    cfg = client.get("/api/subscription", headers=student["headers"]).json()["manual_billing"]
    assert set(cfg["contacts"]) == {"telegram", "email"}
    assert cfg["contacts"]["telegram"] == "https://t.me/anatova_billing"


# ============================================================================= admin: list / inspect / status


def test_admin_can_list_and_filter_requests(client, student, pro, admin):
    client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"])
    client.post("/api/billing/manual/request", json={"plan": "PREMIUM", "preferred_contact": "telegram"}, headers=pro["headers"])
    all_items = client.get("/api/admin/billing/manual-requests", headers=admin["headers"]).json()
    assert all_items["total"] >= 2
    only_pro = client.get("/api/admin/billing/manual-requests", params={"plan": "PRO"}, headers=admin["headers"]).json()
    assert all(x["requested_plan"] == "PRO" for x in only_pro["items"])
    newest_first = [x["created_at"] for x in all_items["items"]]
    assert newest_first == sorted(newest_first, reverse=True)


def test_admin_can_inspect_one_request_with_full_detail(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email", "message": "please"}, headers=student["headers"]).json()["id"]
    r = client.get(f"/api/admin/billing/manual-requests/{rid}", headers=admin["headers"])
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == student["email"] and body["message"] == "please" and body["admin_note"] == ""


def test_unknown_request_id_is_404(client, admin):
    assert client.get("/api/admin/billing/manual-requests/does-not-exist", headers=admin["headers"]).status_code == 404


def test_admin_can_mark_contacted_then_payment_pending(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    r1 = client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "contacted"}, headers=admin["headers"])
    assert r1.status_code == 200 and r1.json()["status"] == "contacted" and r1.json()["reviewed_by"] == admin["id"]
    r2 = client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "payment_pending", "admin_note": "waiting on transfer"}, headers=admin["headers"])
    assert r2.status_code == 200 and r2.json()["status"] == "payment_pending" and r2.json()["admin_note"] == "waiting on transfer"


def test_status_endpoint_refuses_to_directly_approve(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    r = client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "approved"}, headers=admin["headers"])
    assert r.status_code == 422  # approval only ever happens through /activate


def test_status_change_on_an_already_resolved_request_is_rejected(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={}, headers=admin["headers"])
    r = client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "contacted"}, headers=admin["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_pending"


# ============================================================================= admin: activation / rejection


def test_admin_can_activate_pro(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    r = client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30, "payment_reference": "sber-1234"}, headers=admin["headers"])
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["request"]["status"] == "approved" and body["request"]["activated_plan"] == "PRO" and body["request"]["payment_reference"] == "sber-1234"
    assert body["entitlements"]["plan"] == "PRO"
    assert plan_of(client, student) == "PRO"


def test_admin_can_activate_premium(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PREMIUM", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PREMIUM", "days": 365}, headers=admin["headers"])
    assert plan_of(client, student) == "PREMIUM"


def test_activation_can_override_the_requested_plan(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PREMIUM", "days": 30}, headers=admin["headers"])
    assert plan_of(client, student) == "PREMIUM" and req_row(rid).activated_plan == "PREMIUM"


def test_activation_is_idempotent_against_duplicate_calls(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    body = {"plan": "PRO", "days": 30}
    r1 = client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json=body, headers=admin["headers"])
    r2 = client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json=body, headers=admin["headers"])
    assert r1.status_code == 200 and r2.status_code == 409
    assert sub_of(student["id"]).expires_at.isoformat() == r1.json()["request"]["expires_at"].replace("Z", "+00:00")
    with dbsession.SessionLocal() as s:
        assert s.query(Subscription).filter_by(user_id=student["id"]).count() == 1  # never duplicated
    assert plan_of(client, student) == "PRO"


def test_admin_can_reject_with_a_reason(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    r = client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={"admin_note": "no payment received"}, headers=admin["headers"])
    assert r.status_code == 200 and r.json()["status"] == "rejected" and r.json()["admin_note"] == "no payment received"
    assert plan_of(client, student) == "FREE"  # rejection never touches the Subscription row


def test_rejecting_an_already_rejected_request_fails(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={}, headers=admin["headers"])
    r = client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={}, headers=admin["headers"])
    assert r.status_code == 409


def test_activating_a_rejected_request_is_refused(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={}, headers=admin["headers"])
    r = client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30}, headers=admin["headers"])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "not_activatable"


def test_a_new_request_can_be_filed_after_the_previous_one_is_resolved(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={}, headers=admin["headers"])
    r = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"])
    assert r.status_code == 201  # the earlier one is terminal (rejected), so it no longer blocks a new one


# ============================================================================= security: admin-only, IDOR


def test_non_admin_cannot_list_or_act_on_requests(client, student, pro):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    assert client.get("/api/admin/billing/manual-requests", headers=pro["headers"]).status_code == 403
    assert client.get(f"/api/admin/billing/manual-requests/{rid}", headers=pro["headers"]).status_code == 403
    assert client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30}, headers=pro["headers"]).status_code == 403
    assert client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={}, headers=pro["headers"]).status_code == 403
    assert client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "contacted"}, headers=pro["headers"]).status_code == 403
    assert plan_of(client, student) == "FREE"  # none of the refused attempts had any effect


def test_a_user_cannot_target_another_users_id_because_no_such_endpoint_exists():
    """There is no user-facing 'read/act on request by id' endpoint at all (IDOR-by-design elimination): users only ever
    see their OWN latest active request, via /api/subscription, and withdraw it without naming it. This documents that
    the attack surface does not exist."""
    import re

    from app.main import app

    paths = app.openapi()["paths"]
    user_manual_paths = sorted(p for p in paths if p.startswith("/api/billing/manual") and "admin" not in p)
    assert user_manual_paths == ["/api/billing/manual/request", "/api/billing/manual/request/cancel"]
    assert not any(re.search(r"\{.*id.*\}", p) for p in user_manual_paths)  # no id-parameterised user route to attack


# ============================================================================= subscription / entitlements effects


def test_activation_sets_status_source_and_expiration_correctly(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    before = datetime.now(timezone.utc)
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30}, headers=admin["headers"])
    sub = sub_of(student["id"])
    assert sub.plan == "PRO" and sub.status == "active" and sub.source == "admin_manual"
    assert abs((sub.expires_at - (before + timedelta(days=30))).total_seconds()) < 5


def test_entitlements_reflect_the_new_plan_immediately(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PREMIUM", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PREMIUM", "days": 30}, headers=admin["headers"])
    ents = client.get("/api/auth/me", headers=student["headers"]).json()["entitlements"]
    assert ents["plan"] == "PREMIUM" and "mcq_generate" in ents["features"]  # a PREMIUM-only feature


def test_expired_manual_subscription_does_not_retain_paid_access(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30}, headers=admin["headers"])
    assert plan_of(client, student) == "PRO"
    with dbsession.SessionLocal() as s:
        s.scalar(select(Subscription).where(Subscription.user_id == student["id"])).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        s.commit()
    assert plan_of(client, student) == "FREE"


def test_quotas_continue_to_work_after_manual_activation(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30}, headers=admin["headers"])
    me = client.get("/api/auth/me", headers=student["headers"]).json()
    assert me["entitlements"]["plan"] == "PRO"
    sub = client.get("/api/subscription", headers=student["headers"]).json()
    assert "chat" in sub["current"]["quotas"]  # per-plan quota enforcement (app/services/entitlements.QUOTAS) is untouched by manual activation


# ============================================================================= security: no secret/card data, audit trail


def test_manual_request_table_holds_no_card_or_payment_credential_columns():
    cols = {c.name for c in ManualSubscriptionRequest.__table__.columns}
    assert not {"card_number", "cvv", "cvc", "pan", "card", "expiry", "iban", "bank_account", "password", "token", "secret"} & cols


def test_regular_users_never_see_admin_only_fields(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "contacted", "admin_note": "internal note, private"}, headers=admin["headers"])
    mine = client.get("/api/subscription", headers=student["headers"]).json()["manual_request"]
    assert "internal note" not in str(mine) and "admin_note" not in mine and "reviewed_by" not in mine


def test_activation_and_rejection_create_an_audit_trail(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": 30, "payment_reference": "ref-99"}, headers=admin["headers"])
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(AuditLog).where(AuditLog.action == "admin.manual_billing_activated", AuditLog.entity_id == rid))
        assert row is not None and row.user_id == admin["id"] and row.meta["user"] == student["id"] and row.meta["plan"] == "PRO" and row.meta["old"] == "pending"

    rid2 = client.post("/api/billing/manual/request", json={"plan": "PREMIUM", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid2}/reject", json={"admin_note": "n/a"}, headers=admin["headers"])
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(AuditLog).where(AuditLog.action == "admin.manual_billing_rejected", AuditLog.entity_id == rid2))
        assert row is not None and row.meta["new"] == "rejected"


def test_status_change_creates_an_audit_row_with_old_and_new_status(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "contacted"}, headers=admin["headers"])
    with dbsession.SessionLocal() as s:
        row = s.scalar(select(AuditLog).where(AuditLog.action == "admin.manual_billing_status", AuditLog.entity_id == rid))
        assert row is not None and row.meta["old"] == "pending" and row.meta["new"] == "contacted"


def test_there_is_no_payment_processor_endpoint_left(client, student):
    paths = set(client.app.openapi()["paths"])
    assert not any(p.startswith(("/api/billing/checkout", "/api/billing/webhook", "/api/billing/portal", "/api/billing/cancel", "/api/billing/resume")) for p in paths)
    assert client.post("/api/billing/checkout", json={"plan": "PRO"}, headers=student["headers"]).status_code in (404, 405)


def test_billing_config_returns_contacts_and_display_prices(client, student, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "MANUAL_BILLING_WHATSAPP_URL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_EMAIL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_TELEGRAM_URL", "https://t.me/anatova_billing")
    monkeypatch.setattr(settings, "MANUAL_PRICE_PRO", "990 RUB / month")
    monkeypatch.setattr(settings, "MANUAL_PRICE_PREMIUM", "")
    cfg = client.get("/api/billing/config", headers=student["headers"]).json()
    assert cfg["contacts"] == {"telegram": "https://t.me/anatova_billing"} and cfg["prices"] == {"PRO": "990 RUB / month", "PREMIUM": None}
    plans = {p["plan"]: p for p in client.get("/api/subscription", headers=student["headers"]).json()["plans"]}
    assert plans["PRO"]["price"] == "990 RUB / month"


def test_a_user_can_withdraw_their_own_open_request(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "telegram"}, headers=student["headers"]).json()["id"]
    r = client.post("/api/billing/manual/request/cancel", headers=student["headers"])
    assert r.status_code == 200 and r.json()["status"] == "cancelled" and req_row(rid).status == "cancelled"
    assert client.post("/api/billing/manual/request/cancel", headers=student["headers"]).status_code == 404  # nothing open any more
    assert client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "telegram"}, headers=student["headers"]).status_code == 201  # can ask again


# ============================================================================= contract with the frontend


def test_subscription_and_admin_overview_keep_the_shape_the_frontend_reads(client, student, admin):
    """frontend/src/pages/Subscription.tsx and Admin.tsx (BillingTab) read exactly these keys. The 2026-09 removal of the
    payment processors renamed several of them and broke both pages without any backend test noticing."""
    sub = client.get("/api/subscription", headers=student["headers"]).json()
    assert {"current", "billing", "plans", "payments_mode", "planned_features", "manual_billing", "manual_request", "manual_requests"} <= set(sub)
    assert set(sub["billing"]) == {"status", "plan", "source", "expires_at", "started_at"}
    assert set(sub["manual_billing"]) == {"contacts", "prices"} and set(sub["manual_billing"]["prices"]) == {"PRO", "PREMIUM"}
    assert all({"plan", "price", "tagline", "highlights", "features"} <= set(p) for p in sub["plans"])
    ov = client.get("/api/admin/billing/overview", headers=admin["headers"]).json()
    assert set(ov) == {"contacts", "subscriptions", "manual_requests_pending", "expiring_within_7_days"}


def test_open_filter_keeps_a_contacted_request_in_the_list_until_it_is_decided(client, student, admin):
    rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
    ids = lambda status: {x["id"] for x in client.get("/api/admin/billing/manual-requests", params={"status": status}, headers=admin["headers"]).json()["items"]}  # noqa: E731
    assert rid in ids("open") and rid in ids("pending")
    client.post(f"/api/admin/billing/manual-requests/{rid}/status", json={"status": "contacted"}, headers=admin["headers"])
    assert rid in ids("open") and rid not in ids("pending")
    client.post(f"/api/admin/billing/manual-requests/{rid}/reject", json={"admin_note": "x"}, headers=admin["headers"])
    assert rid not in ids("open") and rid in ids("rejected")
    assert client.get("/api/admin/billing/manual-requests", params={"status": "nonsense"}, headers=admin["headers"]).status_code == 422


def test_request_rejects_an_unconfigured_channel(client, student, monkeypatch):
    monkeypatch.setattr(settings, "MANUAL_BILLING_EMAIL", "")
    reply = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"])
    assert reply.status_code == 422 and reply.json()["detail"]["code"] == "contact_unavailable"


def test_both_open_plans_are_visible_and_withdrawal_targets_only_the_selected_plan(client, student, pro):
    headers = student["headers"]
    for plan in ("PRO", "PREMIUM"):
        assert client.post("/api/billing/manual/request", json={"plan": plan, "preferred_contact": "email"}, headers=headers).status_code == 201
    sub = client.get("/api/subscription", headers=headers).json()
    assert {req["plan"] for req in sub["manual_requests"]} == {"PRO", "PREMIUM"}
    assert client.post("/api/billing/manual/request/cancel", params={"plan": "PRO"}, headers=pro["headers"]).status_code == 404
    assert client.post("/api/billing/manual/request/cancel", params={"plan": "PRO"}, headers=headers).json()["plan"] == "PRO"
    sub = client.get("/api/subscription", headers=headers).json()
    assert [req["plan"] for req in sub["manual_requests"]] == ["PREMIUM"]


def test_renewing_same_plan_preserves_paid_time(client, student, admin):
    def request_and_activate(days):
        rid = client.post("/api/billing/manual/request", json={"plan": "PRO", "preferred_contact": "email"}, headers=student["headers"]).json()["id"]
        result = client.post(f"/api/admin/billing/manual-requests/{rid}/activate", json={"plan": "PRO", "days": days}, headers=admin["headers"])
        assert result.status_code == 200
        return sub_of(student["id"])

    first, renewal = request_and_activate(30), request_and_activate(30)
    assert renewal.expires_at == first.expires_at + timedelta(days=30)
    assert renewal.started_at == first.started_at
