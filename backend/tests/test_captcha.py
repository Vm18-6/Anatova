"""Cloudflare Turnstile on sign-up, password sign-in and password-reset requests: off by default, strict when on."""

from __future__ import annotations

import httpx
import pytest

from app import main as app_main
from app.core import captcha
from app.core.config import settings

PW = "Captcha-Passw0rd!2026"


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setattr(settings, "TURNSTILE_SITE_KEY", "1x00000000000000000000AA")
    monkeypatch.setattr(settings, "TURNSTILE_SECRET_KEY", "2x0000000000000000000000000000000AA")
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        form = dict(x.split("=", 1) for x in request.content.decode().split("&"))
        seen.append(form)
        return httpx.Response(200, json={"success": form.get("response") == "good-token"})

    monkeypatch.setattr(captcha, "_TRANSPORT", httpx.MockTransport(handler))
    return seen


def register(client, email, token=None):
    body = {"email": email, "password": PW, "full_name": "C", "language": "en", "level": "student"}
    if token is not None:
        body["captcha_token"] = token
    return client.post("/api/auth/register", json=body)


def test_off_by_default_nothing_is_asked(client):
    assert not captcha.enabled() and register(client, "nocaptcha@example.com").status_code == 201
    assert client.get("/api/auth/config").json()["captcha_site_key"] == ""


def test_when_on_sign_up_needs_a_solved_challenge(client, on):
    assert client.get("/api/auth/config").json()["captcha_site_key"] == settings.TURNSTILE_SITE_KEY
    assert register(client, "c1@example.com").status_code == 400  # no token
    assert register(client, "c1@example.com", "forged").status_code == 400  # Cloudflare says no
    assert register(client, "c1@example.com", "good-token").status_code == 201
    assert on[-1]["secret"] == settings.TURNSTILE_SECRET_KEY and on[-1]["response"] == "good-token"
    assert "secret" not in client.get("/api/auth/config").text.lower().replace("captcha_site_key", "")


def test_password_reset_requests_need_it_too(client, on, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "k")
    monkeypatch.setattr(settings, "EMAIL_FROM", "n@example.org")
    assert client.post("/api/auth/password-reset/request", json={"email": "x@example.com"}).status_code == 400
    assert client.post("/api/auth/password-reset/request", json={"email": "x@example.com", "captcha_token": "good-token"}).status_code == 200


def test_if_cloudflare_cannot_be_reached_the_request_is_refused(client, on, monkeypatch):
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(captcha, "_TRANSPORT", httpx.MockTransport(down))
    assert register(client, "c2@example.com", "good-token").status_code == 503


def test_the_content_security_policy_lets_the_widget_load_only_when_it_is_on():
    assert "challenges.cloudflare.com" not in app_main.build_csp(False)
    csp = app_main.build_csp(False, True)
    assert "script-src 'self' https://challenges.cloudflare.com" in csp and "frame-src https://challenges.cloudflare.com" in csp


def test_when_on_password_sign_in_requires_a_solved_challenge(client, on):
    assert register(client, "captcha-login@example.com", "good-token").status_code == 201
    body = {"email": "captcha-login@example.com", "password": PW}
    assert client.post("/api/auth/login", json=body).status_code == 400
    assert client.post("/api/auth/login", json={**body, "captcha_token": "good-token"}).status_code == 200
