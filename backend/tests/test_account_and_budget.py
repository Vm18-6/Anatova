"""Account deletion (right to erasure), the platform-wide daily AI budget and the Render auto-migrate default."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import String, Text, func, select

from app.ai import router as llm
from app.core.config import Settings, settings
from app.db import session as dbsession
from app.db.session import Base
from app.db.models import AuditLog, Document, GlobalUsage, Question, User
from app.services import ai_budget
from tests.conftest import PASSWORD, make_user


def leftovers(uid: str, email: str) -> dict[str, int]:
    """Every row of every table whose text columns still contain the user's id or e-mail address (the audit trail is checked separately)."""
    found: dict[str, int] = {}
    with dbsession.SessionLocal() as s:
        for table in Base.metadata.sorted_tables:
            cols = [c for c in table.columns if isinstance(c.type, (String, Text))]
            if not cols:
                continue
            n = 0
            for c in cols:
                n += s.scalar(select(func.count()).select_from(table).where(c.in_([uid, email]))) or 0
            if n:
                found[table.name] = n
    return found


def test_deleting_an_account_removes_everything_the_learner_created(client, fake_llm):
    u = make_user(client, "PREMIUM")
    h = u["headers"]
    email = client.get("/api/auth/me", headers=h).json()["email"]
    chat = client.post("/api/chat", headers=h, json={"message": "What is anaphylaxis?"}).json()
    client.post("/api/bookmarks", headers=h, json={"kind": "message", "ref_id": chat["message"]["id"]})
    with dbsession.SessionLocal() as s:
        s.add(Document(owner_id=u["id"], title="My private notes", visibility="private"))
        s.add(Question(stem="Generated for me", options=[{"key": "A", "text": "x"}, {"key": "B", "text": "y"}], correct_key="A", status="validated", origin="ai", created_by=u["id"]))
        s.commit()
    assert leftovers(u["id"], email)  # the account does own data to begin with

    assert client.post("/api/auth/delete-account", headers=h, json={"email": "someone.else@example.com", "password": PASSWORD}).status_code == 400
    assert client.post("/api/auth/delete-account", headers=h, json={"email": email, "password": "not-the-password"}).status_code == 400
    assert client.get("/api/auth/me", headers=h).status_code == 200  # a refused request deletes nothing

    r = client.post("/api/auth/delete-account", headers=h, json={"email": email.upper(), "password": PASSWORD})
    assert r.status_code == 200 and r.json() == {"ok": True}

    assert client.get("/api/auth/me", headers=h).status_code == 401  # the old session is useless
    assert client.post("/api/auth/login", json={"email": email, "password": PASSWORD}).status_code == 401
    assert leftovers(u["id"], email) == {}
    with dbsession.SessionLocal() as s:
        assert s.scalar(select(Document).where(Document.title == "My private notes")) is None
        assert s.scalar(select(Question).where(Question.stem == "Generated for me")) is None
        trail = list(s.scalars(select(AuditLog).where(AuditLog.action == "auth.account_deleted")))
        assert trail and all(a.user_id is None and a.ip == "" and a.user_agent == "" for a in trail)
        assert not [a for a in s.scalars(select(AuditLog)) if a.user_id == u["id"] or a.entity_id == u["id"]]  # nothing in the trail points at the person any more


def test_other_learners_are_untouched(client, fake_llm):
    gone, stays = make_user(client, "PREMIUM"), make_user(client, "PREMIUM")
    client.post("/api/chat", headers=stays["headers"], json={"message": "What is sepsis?"})
    email = client.get("/api/auth/me", headers=gone["headers"]).json()["email"]
    assert client.post("/api/auth/delete-account", headers=gone["headers"], json={"email": email, "password": PASSWORD}).status_code == 200
    assert client.get("/api/auth/me", headers=stays["headers"]).status_code == 200
    assert client.get("/api/conversations", headers=stays["headers"]).json()["total"] == 1


def test_a_google_only_account_confirms_with_its_address_alone(client):
    u = make_user(client, "FREE")
    email = client.get("/api/auth/me", headers=u["headers"]).json()["email"]
    with dbsession.SessionLocal() as s:
        s.get(User, u["id"]).password_set = False
        s.commit()
    assert client.post("/api/auth/delete-account", headers=u["headers"], json={"email": "wrong@example.com"}).status_code == 400
    assert client.post("/api/auth/delete-account", headers=u["headers"], json={"email": email}).status_code == 200


def test_an_administrator_cannot_delete_the_account_through_the_api(client):
    a = make_user(client, "PREMIUM", role="admin")
    email = client.get("/api/auth/me", headers=a["headers"]).json()["email"]
    assert client.post("/api/auth/delete-account", headers=a["headers"], json={"email": email, "password": PASSWORD}).status_code == 403
    assert client.get("/api/auth/me", headers=a["headers"]).status_code == 200


def test_deleting_an_account_needs_a_session(client):
    assert client.post("/api/auth/delete-account", json={"email": "x@example.com", "password": "y"}).status_code == 401


# ------------------------------------------------------------------ platform-wide AI budget


@pytest.fixture
def clean_budget():
    with dbsession.SessionLocal() as s:
        s.query(GlobalUsage).delete()
        s.commit()
    yield


def test_the_budget_is_off_by_default_and_never_counts(clean_budget):
    assert settings.GLOBAL_DAILY_LLM_CALLS == 0
    assert all(ai_budget.try_consume() for _ in range(5))
    assert ai_budget.used_today() == 0


def test_the_budget_stops_calls_at_the_cap_and_answers_fall_back_to_sources(client, premium, fake_llm, monkeypatch, clean_budget):
    monkeypatch.setattr(settings, "GLOBAL_DAILY_LLM_CALLS", 3)
    assert [ai_budget.try_consume() for _ in range(5)] == [True, True, True, False, False]
    assert ai_budget.used_today() == 3
    with pytest.raises(llm.AIUnavailable):
        llm.complete("fast", [llm.ChatMessage("user", "hello")])
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "What is anaphylaxis?"})
    assert r.status_code == 200
    assert "extractive summary" in r.json()["message"]["content"]  # no model was called: the answer is a summary of the retrieved sources
    assert not [c for c in fake_llm.calls if not c["json"]]  # and the model was never asked to write one


def test_a_cached_answer_does_not_spend_the_budget(monkeypatch, fake_llm, clean_budget):
    monkeypatch.setattr(settings, "GLOBAL_DAILY_LLM_CALLS", 10)
    msg = [llm.ChatMessage("user", "cache me")]
    llm.complete("fast", msg, cache_ttl=60)
    llm.complete("fast", msg, cache_ttl=60)
    assert ai_budget.used_today() == 1


def test_the_budget_counter_fails_open(monkeypatch):
    monkeypatch.setattr(settings, "GLOBAL_DAILY_LLM_CALLS", 1)
    monkeypatch.setattr(dbsession, "SessionLocal", lambda: (_ for _ in ()).throw(RuntimeError("database down")))
    assert ai_budget.try_consume() is True  # a database problem must not switch the AI off for everyone


# ------------------------------------------------------------------ Render


def test_migrations_run_by_themselves_on_render(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    assert Settings(_env_file=None).auto_migrate is False
    monkeypatch.setenv("RENDER", "true")
    assert Settings(_env_file=None).auto_migrate is True
    monkeypatch.delenv("RENDER")
    monkeypatch.setenv("AUTO_MIGRATE", "true")
    assert Settings(_env_file=None).auto_migrate is True


def test_the_quotas_are_modest():
    from app.services.entitlements import QUOTAS

    assert QUOTAS["FREE"]["chat"] <= 10 and QUOTAS["PRO"]["chat"] <= 60 and QUOTAS["PREMIUM"]["chat"] <= 150


# ------------------------------------------------------------------ an administrator deleting an account


def test_an_administrator_can_delete_a_learner_account_completely(client, admin, fake_llm):
    u = make_user(client, "PREMIUM")
    email = client.get("/api/auth/me", headers=u["headers"]).json()["email"]
    client.post("/api/chat", headers=u["headers"], json={"message": "What is anaphylaxis?"})
    assert leftovers(u["id"], email)
    r = client.delete(f"/api/admin/users/{u['id']}", headers=admin["headers"])
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert leftovers(u["id"], email) == {}
    assert client.get("/api/auth/me", headers=u["headers"]).status_code == 401
    with dbsession.SessionLocal() as s:
        entry = s.scalars(select(AuditLog).where(AuditLog.action == "admin.user_deleted").order_by(AuditLog.created_at.desc())).first()
        assert entry.user_id == admin["id"] and entry.entity_id == ""  # the trail says who deleted, not whom


def test_only_administrators_can_delete_and_never_themselves_or_another_administrator(client, admin, student):
    other = make_user(client, "PREMIUM", role="admin")
    assert client.delete(f"/api/admin/users/{student['id']}", headers=student["headers"]).status_code == 403
    assert client.delete(f"/api/admin/users/{admin['id']}", headers=admin["headers"]).status_code == 400
    assert client.delete(f"/api/admin/users/{other['id']}", headers=admin["headers"]).status_code == 400
    assert client.delete("/api/admin/users/does-not-exist", headers=admin["headers"]).status_code == 404
    assert client.get("/api/auth/me", headers=other["headers"]).status_code == 200
    assert client.get("/api/auth/me", headers=student["headers"]).status_code == 200


# ------------------------------------------------------------------ open beta: every new account starts with a trial of all features


def test_a_new_account_gets_the_trial_plan_for_the_configured_days_then_returns_to_free(client, monkeypatch):
    from datetime import timedelta

    from app.core.security import utcnow
    from app.db.models import Subscription

    monkeypatch.setattr(settings, "NEW_USER_TRIAL_DAYS", 30)
    r = client.post("/api/auth/register", json={"email": "beta.tester@example.com", "password": PASSWORD, "full_name": "Beta", "language": "en", "level": "student"})
    assert r.status_code == 201
    ent_ = r.json()["user"]["entitlements"]
    assert ent_["plan"] == "PREMIUM" and "osce" in ent_["features"] and "cases" in ent_["features"]
    with dbsession.SessionLocal() as s:
        sub = s.query(Subscription).filter_by(user_id=r.json()["user"]["id"]).one()
        assert sub.source == "trial" and 29 <= (sub.expires_at - utcnow()).days <= 30
        sub.expires_at = utcnow() - timedelta(days=1)  # the trial ends
        s.commit()
    me = client.get("/api/auth/me", headers={"Authorization": "Bearer " + r.json()["access_token"]}).json()
    assert me["entitlements"]["plan"] == "FREE" and "osce" not in me["entitlements"]["features"]


def test_the_trial_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "NEW_USER_TRIAL_DAYS", 0)
    r = client.post("/api/auth/register", json={"email": "no.trial@example.com", "password": PASSWORD, "full_name": "N", "language": "en", "level": "student"})
    assert r.json()["user"]["entitlements"]["plan"] == "FREE"


def test_the_trial_keeps_the_daily_quotas_of_its_plan(client, monkeypatch, fake_llm):
    from app.services import entitlements as ent_svc

    monkeypatch.setattr(settings, "NEW_USER_TRIAL_DAYS", 30)
    monkeypatch.setitem(ent_svc.QUOTAS["PREMIUM"], "chat", 1)
    r = client.post("/api/auth/register", json={"email": "quota.tester@example.com", "password": PASSWORD, "full_name": "Q", "language": "en", "level": "student"})
    h = {"Authorization": "Bearer " + r.json()["access_token"]}
    assert client.post("/api/chat", headers=h, json={"message": "What is sepsis?"}).status_code == 200
    assert client.post("/api/chat", headers=h, json={"message": "What is asthma?"}).status_code == 429


# ------------------------------------------------------------------ an outage must not eat the learner's daily allowance


def test_a_failed_generation_gives_the_quota_back(client, premium, fake_llm, monkeypatch):
    from app.services import entitlements as ent_svc

    monkeypatch.setitem(ent_svc.QUOTAS["PREMIUM"], "ai_generate", 2)
    h = premium["headers"]
    fake_llm.fail = True
    for _ in range(3):  # three failures in a row: none of them may count
        assert client.post("/api/flashcards/generate", headers=h, json={"topic": "anaphylaxis", "count": 3}).status_code == 503
    assert client.post("/api/mcq/generate", headers=h, json={"topic": "sepsis", "count": 2}).json()["error"]
    quota = client.get("/api/auth/me", headers=h).json()["entitlements"]["quotas"]["ai_generate"]
    assert quota["used"] == 0 and quota["limit"] == 2
    fake_llm.fail = False
    llm.registry.reset()  # the outage opened the circuit breaker
    assert client.post("/api/flashcards/generate", headers=h, json={"topic": "anaphylaxis", "count": 2}).status_code == 201
    assert client.get("/api/auth/me", headers=h).json()["entitlements"]["quotas"]["ai_generate"]["used"] == 1  # a successful one is spent


def test_releasing_quota_never_goes_below_zero(client, premium, db):
    from app.db.models import User
    from app.services import entitlements as ent_svc

    u = db.get(User, premium["id"])
    ent_svc.release_quota(db, u, "ai_generate", 5)
    assert ent_svc.usage_today(db, u.id, "ai_generate") == 0


def test_a_learner_can_download_everything_held_about_them(client, premium, student):
    h = premium["headers"]
    client.post("/api/feedback", json={"kind": "suggestion", "message": "Please add dark mode to the OSCE timer."}, headers=h)
    client.post("/api/flashcards", json={"front": "Q?", "back": "A."}, headers=h)
    r = client.get("/api/auth/export-data", headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    data = r.json()
    assert data["account"]["email"] == premium["email"] and data["profile"]["language"]
    assert any("dark mode" in f["message"] for f in data["user_feedback"])
    assert any(c["front"] == "Q?" for c in data["flashcards"])
    text = r.text
    assert "password_hash" not in text and "token_hash" not in text and "refresh_tokens" not in data
    other = client.get("/api/auth/export-data", headers=student["headers"]).json()
    assert "dark mode" not in json.dumps(other)  # someone else's data is never in it
    assert client.get("/api/auth/export-data").status_code == 401
