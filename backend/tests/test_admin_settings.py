"""The platform settings and the plans, changed from the admin console without redeploying."""

from __future__ import annotations

import pytest
from sqlalchemy import delete

from app.core.config import settings
from app.db.models import AppSetting
from app.services import entitlements as ent
from app.services import referrals
from app.services import runtime_settings as rs


@pytest.fixture(autouse=True)
def _clean(db):
    yield
    db.execute(delete(AppSetting))
    db.commit()
    rs.apply_overrides(db)


def put(client, admin, key, value):
    return client.put(f"/api/admin/settings/{key}", headers=admin["headers"], json={"value": value})


def test_only_an_administrator_can_see_or_change_the_settings(client, admin, student):
    assert client.get("/api/admin/settings", headers=student["headers"]).status_code == 403
    assert put(client, {"headers": student["headers"]}, "MANUAL_PRICE_PRO", "1").status_code == 403
    assert client.get("/api/admin/settings", headers=admin["headers"]).status_code == 200


def test_the_overview_lists_the_groups_with_the_current_value_and_where_it_comes_from(client, admin):
    ov = client.get("/api/admin/settings", headers=admin["headers"]).json()
    names = [g["name"] for g in ov["groups"]]
    assert names == ["Site", "Contact and prices", "Access", "AI", "Community"]
    flat = {i["key"]: i for g in ov["groups"] for i in g["items"]}
    assert flat["REFERRAL_REWARD_DAYS"]["value"] == referrals.REWARD_DAYS and flat["REFERRAL_REWARD_DAYS"]["overridden"] is False and flat["CHAT_ENABLED"]["kind"] == "bool"
    assert set(ov["plans"]["features"]) == set(ent.FEATURE_MIN_PLAN) and ov["plans"]["names"] == ["FREE", "PRO", "PREMIUM"]
    assert not any("KEY" in k or "SECRET" in k or "TOKEN" in k or "PASSWORD" in k or "DATABASE" in k for k in flat)  # secrets are never in the console


def test_a_change_applies_at_once_is_stored_and_can_be_reset(client, admin, db):
    assert put(client, admin, "MANUAL_PRICE_PRO", "300 EGP").json() == {"key": "MANUAL_PRICE_PRO", "value": "300 EGP"}
    assert settings.MANUAL_PRICE_PRO == "300 EGP"
    assert db.get(AppSetting, "MANUAL_PRICE_PRO").value == "300 EGP"
    flat = {i["key"]: i for g in client.get("/api/admin/settings", headers=admin["headers"]).json()["groups"] for i in g["items"]}
    assert flat["MANUAL_PRICE_PRO"]["overridden"] is True and flat["MANUAL_PRICE_PRO"]["default"] == ""
    assert put(client, admin, "REFERRAL_REWARD_DAYS", 14).status_code == 200 and referrals.REWARD_DAYS == 14
    assert client.delete("/api/admin/settings/REFERRAL_REWARD_DAYS", headers=admin["headers"]).json()["value"] == 7 and referrals.REWARD_DAYS == 7
    assert client.delete("/api/admin/settings/MANUAL_PRICE_PRO", headers=admin["headers"]).json()["value"] == ""
    assert db.get(AppSetting, "MANUAL_PRICE_PRO") is None


def test_a_restart_reads_the_stored_values_again(client, admin, db):
    put(client, admin, "NEW_USER_TRIAL_DAYS", 5)
    settings.NEW_USER_TRIAL_DAYS = 99  # what a fresh process starts with: the environment's value
    rs._applied.discard("NEW_USER_TRIAL_DAYS")
    rs.apply_overrides(db)
    assert settings.NEW_USER_TRIAL_DAYS == 5


def test_values_that_do_not_fit_are_refused_with_a_sentence(client, admin):
    assert put(client, admin, "NEW_USER_TRIAL_DAYS", 4000).status_code == 422
    assert put(client, admin, "NEW_USER_TRIAL_DAYS", "ten").status_code == 422
    assert put(client, admin, "ALLOW_REGISTRATION", "yes").status_code == 422
    assert put(client, admin, "MANUAL_BILLING_TELEGRAM_URL", "http://t.me/x").status_code == 422
    assert "https://" in put(client, admin, "SUPPORT_TELEGRAM_URL", "t.me/x").json()["detail"]
    assert put(client, admin, "SUPPORT_EMAIL", "not-an-address").status_code == 422
    assert put(client, admin, "NEW_USER_TRIAL_PLAN", "GOLD").status_code == 422
    assert put(client, admin, "ANNOUNCEMENT_TEXT", "x" * 301).status_code == 422
    assert put(client, admin, "NOT_A_SETTING", 1).status_code == 404
    assert client.delete("/api/admin/settings/NOT_A_SETTING", headers=admin["headers"]).status_code == 404


def test_production_keeps_at_least_one_subscription_contact(client, admin, monkeypatch):
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    monkeypatch.setattr(settings, "MANUAL_BILLING_WHATSAPP_URL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_EMAIL", "")
    monkeypatch.setattr(settings, "MANUAL_BILLING_TELEGRAM_URL", "https://t.me/anatova_support")
    r = put(client, admin, "MANUAL_BILLING_TELEGRAM_URL", "")
    assert r.status_code == 422 and "at least one subscription contact" in r.json()["detail"]
    assert put(client, admin, "MANUAL_BILLING_EMAIL", "billing@example.com").status_code == 200
    assert put(client, admin, "MANUAL_BILLING_TELEGRAM_URL", "").status_code == 200  # now another contact remains
    monkeypatch.undo()


def test_the_chat_switch_and_the_announcement_reach_the_public_config(client, admin):
    cfg = client.get("/api/auth/config").json()
    assert cfg["chat_enabled"] is False and cfg["announcement"] is None
    put(client, admin, "CHAT_ENABLED", True)
    put(client, admin, "ANNOUNCEMENT_TEXT", "Maintenance tonight at 22:00")
    put(client, admin, "ANNOUNCEMENT_TONE", "warn")
    cfg = client.get("/api/auth/config").json()
    assert cfg["chat_enabled"] is True and cfg["announcement"] == {"text": "Maintenance tonight at 22:00", "tone": "warn"}
    client.delete("/api/admin/settings/ANNOUNCEMENT_TEXT", headers=admin["headers"])
    assert client.get("/api/auth/config").json()["announcement"] is None


def test_moving_a_feature_to_another_plan_takes_effect_for_learners_at_once(client, admin, pro):
    assert client.get("/api/flashcards", headers=pro["headers"]).status_code == 200
    ov = client.get("/api/admin/settings", headers=admin["headers"]).json()["plans"]
    features = {**ov["features"], "flashcards": "PREMIUM"}
    r = client.put("/api/admin/settings/plans/all", headers=admin["headers"], json={"features": features})
    assert r.status_code == 200 and r.json()["features"]["flashcards"] == "PREMIUM" and r.json()["overridden"]["features"] is True
    denied = client.get("/api/flashcards", headers=pro["headers"])
    assert denied.status_code == 403 and denied.json()["detail"]["required_plan"] == "PREMIUM"
    assert client.delete("/api/admin/settings/plans/all", headers=admin["headers"]).json()["features"]["flashcards"] == "PRO"
    assert client.get("/api/flashcards", headers=pro["headers"]).status_code == 200


def test_the_daily_quotas_of_a_plan_can_be_changed(client, admin):
    ov = client.get("/api/admin/settings", headers=admin["headers"]).json()["plans"]
    quotas = {p: dict(v) for p, v in ov["quotas"].items()}
    quotas["FREE"]["chat"] = 3
    quotas["PRO"]["research"] = None  # no limit
    assert client.put("/api/admin/settings/plans/all", headers=admin["headers"], json={"quotas": quotas}).status_code == 200
    assert ent.QUOTAS["FREE"]["chat"] == 3 and ent.QUOTAS["PRO"]["research"] is None
    client.delete("/api/admin/settings/plans/all", headers=admin["headers"])
    assert ent.QUOTAS["FREE"]["chat"] == 10 and ent.QUOTAS["PRO"]["research"] == 10


def test_bad_plans_are_refused(client, admin):
    ov = client.get("/api/admin/settings", headers=admin["headers"]).json()["plans"]
    bad_plan = {**ov["features"], "cases": "GOLD"}
    assert client.put("/api/admin/settings/plans/all", headers=admin["headers"], json={"features": bad_plan}).status_code == 422
    missing = {k: v for k, v in ov["features"].items() if k != "cases"}
    assert client.put("/api/admin/settings/plans/all", headers=admin["headers"], json={"features": missing}).status_code == 422
    extra = {**ov["features"], "teleportation": "FREE"}
    assert client.put("/api/admin/settings/plans/all", headers=admin["headers"], json={"features": extra}).status_code == 422
    quotas = {p: dict(v) for p, v in ov["quotas"].items()}
    quotas["FREE"]["chat"] = -1
    assert client.put("/api/admin/settings/plans/all", headers=admin["headers"], json={"quotas": quotas}).status_code == 422
    assert ent.FEATURE_MIN_PLAN["cases"] == "PREMIUM"  # nothing was applied


def test_every_change_is_in_the_audit_log(client, admin):
    from app.db.models import AuditLog
    from app.db.session import SessionLocal
    from sqlalchemy import select

    put(client, admin, "GROUPS_MAX_OWNED", 5)
    with SessionLocal() as s:
        row = s.scalar(select(AuditLog).where(AuditLog.action == "admin.setting_set", AuditLog.entity_id == "GROUPS_MAX_OWNED").order_by(AuditLog.created_at.desc()))
        assert row and row.meta["new"] == 5 and row.meta["old"] == 3
