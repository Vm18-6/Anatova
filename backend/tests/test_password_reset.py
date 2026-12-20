"""Forgotten password: a one-hour link that works once, never reveals who has an account, and ends every old session."""

from __future__ import annotations

import re

import jwt
import pytest

from app.core.config import settings
from app.services import mailer, password_reset

OLD = "Old-Passw0rd!2026"
NEW = "New-Passw0rd!2027"


@pytest.fixture
def mail(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "test-key")
    monkeypatch.setattr(settings, "EMAIL_FROM", "no-reply@example.org")
    monkeypatch.setattr(settings, "FRONTEND_URL", "https://app.example.org")
    sent: list[dict] = []
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html: sent.append({"to": to, "subject": subject, "text": text}) or True)
    return sent


def register(client, email, language="en"):
    r = client.post("/api/auth/register", json={"email": email, "password": OLD, "full_name": "Dr Reset", "language": language, "level": "student"})
    assert r.status_code == 201
    return r.json()


def ask(client, email):
    return client.post("/api/auth/password-reset/request", json={"email": email})


def resets(mail) -> list[dict]:
    """The reset messages only (sign-up also sends the confirmation link)."""
    return [m for m in mail if "/reset-password#token=" in m["text"]]


def token_of(message) -> str:
    return re.search(r"token=([A-Za-z0-9._-]+)", message["text"]).group(1)


def test_the_link_resets_the_password_once_and_ends_the_old_sessions(client, mail):
    tokens = register(client, "reset1@example.com")
    assert ask(client, "reset1@example.com").json() == {"ok": True}
    assert len(resets(mail)) == 1 and resets(mail)[0]["to"] == "reset1@example.com"
    token = token_of(resets(mail)[0])

    r = client.post("/api/auth/password-reset/confirm", json={"token": token, "password": NEW})
    assert r.status_code == 200
    assert client.post("/api/auth/login", json={"email": "reset1@example.com", "password": NEW}).status_code == 200
    assert client.post("/api/auth/login", json={"email": "reset1@example.com", "password": OLD}).status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + tokens["access_token"]}).status_code == 401  # the session from before is gone
    again = client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "Another-Passw0rd!2028"})
    assert again.status_code == 400  # a link works once


def test_asking_for_an_unknown_address_looks_exactly_the_same(client, mail):
    known = ask(client, register(client, "reset2@example.com")["user"]["email"])
    unknown = ask(client, "nobody-here@example.com")
    assert known.status_code == unknown.status_code == 200 and known.json() == unknown.json() and len(resets(mail)) == 1


def test_a_weak_password_or_a_forged_or_wrong_purpose_token_is_refused(client, mail):
    register(client, "reset3@example.com")
    ask(client, "reset3@example.com")
    token = token_of(resets(mail)[0])
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/auth/password-reset/confirm", json={"token": token[:-3] + "abc", "password": NEW}).status_code == 400
    wrong = jwt.encode({"sub": "x", "fp": "x", "purpose": "verify_email", "exp": 9999999999, "iss": settings.JWT_ISSUER}, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    assert client.post("/api/auth/password-reset/confirm", json={"token": wrong, "password": NEW}).status_code == 400
    assert client.post("/api/auth/login", json={"email": "reset3@example.com", "password": OLD}).status_code == 200  # nothing changed


def test_a_link_stops_working_when_the_password_changes_another_way(client, mail):
    t = register(client, "reset4@example.com")
    ask(client, "reset4@example.com")
    token = token_of(resets(mail)[0])
    r = client.post("/api/auth/change-password", json={"current_password": OLD, "new_password": NEW}, headers={"Authorization": "Bearer " + t["access_token"]})
    assert r.status_code == 200
    assert client.post("/api/auth/password-reset/confirm", json={"token": token, "password": "Third-Passw0rd!2029"}).status_code == 400


def test_a_second_request_within_a_minute_sends_nothing_but_looks_the_same(client, mail):
    register(client, "reset5@example.com")
    assert ask(client, "reset5@example.com").status_code == 200 and ask(client, "reset5@example.com").status_code == 200
    assert len(resets(mail)) == 1


def test_without_mail_the_request_says_so(client, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "")
    assert ask(client, "anyone@example.com").status_code == 503


@pytest.mark.parametrize("lang", ["ar", "ru", "de"])
def test_the_message_is_in_the_accounts_language(client, mail, lang):
    register(client, f"reset-{lang}@example.com", language=lang)
    ask(client, f"reset-{lang}@example.com")
    assert resets(mail)[0]["subject"] == password_reset.TEXTS[lang][0]
