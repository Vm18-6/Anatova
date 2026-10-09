"""Guessing passwords: attempts are limited per address and client and per client, a stranger cannot lock the owner out, and the refresh token stays out of the JSON."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.core.ratelimit import limiter

PW = "Right-Passw0rd!2026"
STRANGER = {"X-Forwarded-For": "203.0.113.50"}


@pytest.fixture(autouse=True)
def _limits(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 1)  # the test client sends X-Forwarded-For: each value below is "a different connection"
    limiter.reset()
    yield
    limiter.reset()


def attempt(client, email, password="wrong-password-123", ip="198.51.100.7"):
    return client.post("/api/auth/login", json={"email": email, "password": password}, headers={"X-Forwarded-For": ip})


def register(client, email):
    r = client.post("/api/auth/register", json={"email": email, "password": PW, "full_name": "T", "language": "en", "level": "student"})
    assert r.status_code == 201
    return r


def test_repeated_failures_for_an_address_that_does_not_exist_are_throttled_too(client):
    codes = [attempt(client, "ghost@example.com").status_code for _ in range(settings.MAX_FAILED_LOGINS + 2)]
    assert codes[: settings.MAX_FAILED_LOGINS] == [401] * settings.MAX_FAILED_LOGINS and codes[-1] == 429
    r = attempt(client, "ghost@example.com")
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1


def test_ten_attempts_from_one_client_with_different_addresses_end_in_429(client):
    codes = [attempt(client, f"ghost{i}@example.com").status_code for i in range(settings.LOGIN_ATTEMPTS_PER_IP + 3)]
    assert codes[: settings.LOGIN_ATTEMPTS_PER_IP] == [401] * settings.LOGIN_ATTEMPTS_PER_IP
    assert codes[-1] == 429


def test_a_stranger_cannot_lock_the_owner_out(client):
    register(client, "victim@example.com")
    for _ in range(settings.MAX_FAILED_LOGINS + 3):
        attempt(client, "victim@example.com", ip=STRANGER["X-Forwarded-For"])
    assert attempt(client, "victim@example.com", ip=STRANGER["X-Forwarded-For"]).status_code == 429  # the stranger is stopped
    owner = attempt(client, "victim@example.com", PW, ip="192.0.2.44")  # the owner, on their own connection, signs in normally
    assert owner.status_code == 200


def test_the_owner_who_mistypes_is_stopped_on_their_own_connection_only(client):
    register(client, "careless@example.com")
    for _ in range(settings.MAX_FAILED_LOGINS):
        attempt(client, "careless@example.com")
    assert attempt(client, "careless@example.com", PW).status_code == 429  # same connection: waits
    assert attempt(client, "careless@example.com", PW, ip="192.0.2.45").status_code == 200  # another connection: not affected


def test_successful_sign_ins_do_not_use_up_the_allowance(client):
    register(client, "ok@example.com")
    for _ in range(settings.LOGIN_ATTEMPTS_PER_IP * 2):
        assert attempt(client, "ok@example.com", PW).status_code == 200


def test_the_error_is_the_same_for_a_real_and_an_unknown_address(client):
    register(client, "real@example.com")
    a = attempt(client, "real@example.com")
    b = attempt(client, "nobody@example.com")
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_the_refresh_token_is_only_in_the_cookie_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "REFRESH_TOKEN_IN_BODY", False)
    r = client.post("/api/auth/register", json={"email": "refresh-cookie-only@example.com", "password": PW, "full_name": "C", "language": "en", "level": "student"})
    assert r.status_code == 201 and "refresh_token" not in r.json()
    assert any("httponly" in c.lower() for c in r.headers.get_list("set-cookie"))
    again = client.post("/api/auth/refresh", headers={"Origin": "http://testserver"})
    assert again.status_code == 200 and "refresh_token" not in again.json()
