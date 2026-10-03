"""Render deployment: the service learns its public https address from RENDER_EXTERNAL_URL."""

from __future__ import annotations

import pytest

from app.core.config import Settings, get_settings, production_problems

URL = "https://anatova-x1y2.onrender.com"


def fresh(monkeypatch, **env):
    monkeypatch.setitem(Settings.model_config, "env_file", None)  # a developer's own .env must not leak into these checks
    for k in ("FRONTEND_URL", "BACKEND_URL", "CORS_ORIGINS", "RENDER_EXTERNAL_URL"):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return get_settings.__wrapped__()


def test_render_url_fills_frontend_backend_and_cors(monkeypatch):
    s = fresh(monkeypatch, RENDER_EXTERNAL_URL=URL + "/")
    assert (s.FRONTEND_URL, s.BACKEND_URL, s.CORS_ORIGINS) == (URL, URL, URL)


def test_explicit_settings_are_never_overridden(monkeypatch):
    s = fresh(monkeypatch, RENDER_EXTERNAL_URL=URL, FRONTEND_URL="https://app.example.org", CORS_ORIGINS="https://app.example.org")
    assert s.FRONTEND_URL == "https://app.example.org" and s.CORS_ORIGINS == "https://app.example.org" and s.BACKEND_URL == URL


def test_without_render_nothing_changes(monkeypatch):
    s = fresh(monkeypatch)
    assert s.RENDER_EXTERNAL_URL == "" and s.FRONTEND_URL == "" and s.CORS_ORIGINS == Settings.model_fields["CORS_ORIGINS"].default


def test_a_production_configuration_from_render_passes_the_startup_checks(monkeypatch):
    s = fresh(
        monkeypatch, RENDER_EXTERNAL_URL=URL, ENVIRONMENT="production", SECRET_KEY="k" * 48, AUTO_CREATE_TABLES="false", RATE_LIMIT_ENABLED="true",
        DATABASE_URL="postgresql://neondb_owner:pw@ep-x.us-east-1.aws.neon.tech/neondb?sslmode=require", MANUAL_BILLING_TELEGRAM_URL="https://t.me/someone",
        ADMIN_EMAIL="", ADMIN_PASSWORD="",
    )
    assert production_problems(s) == []


def test_http_render_style_url_is_still_refused_in_production(monkeypatch):
    with pytest.raises(RuntimeError, match="FRONTEND_URL"):
        fresh(monkeypatch, RENDER_EXTERNAL_URL="http://insecure.onrender.com", ENVIRONMENT="production", SECRET_KEY="k" * 48, AUTO_CREATE_TABLES="false",
              DATABASE_URL="postgresql://u:pw@ep-x.neon.tech/db", MANUAL_BILLING_TELEGRAM_URL="https://t.me/someone")


def test_the_service_only_migrates_itself_when_asked(monkeypatch):
    assert fresh(monkeypatch).AUTO_MIGRATE is False
    assert fresh(monkeypatch, AUTO_MIGRATE="true").AUTO_MIGRATE is True
