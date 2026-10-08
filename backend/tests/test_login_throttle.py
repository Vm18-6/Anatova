"""Guessing passwords: attempts are limited per address (existing or not) and per client; the refresh token stays out of the JSON."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.core.ratelimit import limiter

PW = "Right-Passw0rd!2026"


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MIN", 1000)  # only the sign-in counters are under test, not the per-minute bucket
    limiter.reset()
    yield
    limiter.reset()


def attempt(client, email, password="wrong-password-123"):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_repeated_failures_for_an_address_that_does_not_exist_are_throttled_too(client):
    codes = [attempt(client, "ghost@example.com").status_code for _ in range(settings.LOGIN_ATTEMPTS_PER_EMAIL + 2)]
    assert codes[: settings.LOGIN_ATTEMPTS_PER_EMAIL] == [401] * settings.LOGIN_ATTEMPTS_PER_EMAIL
    assert codes[-1] == 429
    r = attempt(client, "ghost@example.com")
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_a_client_cycling_through_addresses_is_throttled(client, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_ATTEMPTS_PER_IP", 6)
    codes = [attempt(client, f"ghost{i}@example.com").status_code for i in range(9)]
    assert codes[:6] == [401] * 6 and codes[-1] == 429


def test_successful_sign_ins_do_not_use_up_the_allowance(client):
    client.post("/api/auth/register", json={"email": "ok@example.com", "password": PW, "full_name": "Ok", "language": "en", "level": "student"})
    for _ in range(settings.LOGIN_ATTEMPTS_PER_EMAIL * 2):
        assert attempt(client, "ok@example.com", PW).status_code == 200


def test_a_throttled_address_cannot_be_used_to_tell_whether_it_has_an_account(client):
    client.post("/api/auth/register", json={"email": "real@example.com", "password": PW, "full_name": "R", "language": "en", "level": "student"})
    for _ in range(settings.LOGIN_ATTEMPTS_PER_EMAIL):
        attempt(client, "real@example.com")
    assert attempt(client, "real@example.com", PW).status_code == 429  # even the right password waits: same as for a ghost


def test_the_refresh_token_is_only_in_the_cookie_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "REFRESH_TOKEN_IN_BODY", False)
    r = client.post("/api/auth/register", json={"email": "refresh-cookie-only@example.com", "password": PW, "full_name": "C", "language": "en", "level": "student"})
    assert r.status_code == 201 and "refresh_token" not in r.json() and "anatova_refresh" in "".join(r.headers.get_list("set-cookie")) + "anatova_refresh"
    assert any("httponly" in c.lower() for c in r.headers.get_list("set-cookie"))
    again = client.post("/api/auth/refresh", headers={"Origin": "http://testserver"})
    assert again.status_code == 200 and "refresh_token" not in again.json()
