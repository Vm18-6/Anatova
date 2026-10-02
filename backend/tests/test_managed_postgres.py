"""Managed PostgreSQL (Neon and similar): connection-string handling and connection options. No network: engines are created lazily."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

from app.core.config import Settings, normalize_database_url, production_problems
from app.db import session as dbsession

NEON_DIRECT = "postgresql://neondb_owner:S3cr3t%2Fpw@ep-cool-darkness-a1b2c3d4.us-east-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
NEON_POOLED = NEON_DIRECT.replace("a1b2c3d4.", "a1b2c3d4-pooler.")


@pytest.mark.parametrize(
    "given,expected",
    [
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgres://u:p@h/db?sslmode=require", "postgresql+psycopg://u:p@h/db?sslmode=require"),
        ("  postgresql://u:p@h/db  ", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),  # already names a driver
        ("sqlite:///x.db", "sqlite:///x.db"),
        ("", ""),
    ],
)
def test_managed_postgres_urls_get_the_psycopg_3_driver(given, expected):
    assert normalize_database_url(given) == expected


def test_settings_normalise_both_database_urls():
    s = Settings(DATABASE_URL=NEON_DIRECT, VECTOR_DATABASE_URL=NEON_POOLED)
    assert s.DATABASE_URL.startswith("postgresql+psycopg://") and s.VECTOR_DATABASE_URL.startswith("postgresql+psycopg://")
    assert s.vector_url == s.VECTOR_DATABASE_URL and make_url(s.DATABASE_URL).query["channel_binding"] == "require"  # libpq SSL parameters survive
    assert make_url(s.DATABASE_URL).password == "S3cr3t/pw"  # percent-encoded characters are decoded by SQLAlchemy as before


def test_an_engine_can_be_created_from_a_neon_url_without_psycopg2():
    eng = dbsession.make_engine(normalize_database_url(NEON_DIRECT))  # would raise ModuleNotFoundError: psycopg2 with a bare postgresql:// URL
    assert eng.dialect.driver == "psycopg" and eng.pool.size() == 10


def test_direct_endpoint_keeps_the_statement_timeout(monkeypatch):
    monkeypatch.setattr(dbsession.settings, "DB_STATEMENT_TIMEOUT_MS", 30000)
    args = dbsession._postgres_connect_args(make_url(normalize_database_url(NEON_DIRECT)))
    assert args["options"] == "-c statement_timeout=30000" and "connect_timeout" in args


def test_pooled_endpoint_gets_no_startup_options(monkeypatch):
    """PgBouncer transaction pooling keeps no session state, so a startup option must not be sent through Neon's -pooler host."""
    monkeypatch.setattr(dbsession.settings, "DB_STATEMENT_TIMEOUT_MS", 30000)
    args = dbsession._postgres_connect_args(make_url(normalize_database_url(NEON_POOLED)))
    assert "options" not in args and "connect_timeout" in args


def test_statement_timeout_can_be_disabled(monkeypatch):
    monkeypatch.setattr(dbsession.settings, "DB_STATEMENT_TIMEOUT_MS", 0)
    assert "options" not in dbsession._postgres_connect_args(make_url(normalize_database_url(NEON_DIRECT)))


def test_the_production_validator_accepts_a_neon_url_and_still_refuses_development_credentials():
    ok = dict(ENVIRONMENT="production", SECRET_KEY="k" * 48, CORS_ORIGINS="https://anatova-x.a.run.app", FRONTEND_URL="https://anatova-x.a.run.app", BACKEND_URL="https://anatova-x.a.run.app",
              ADMIN_EMAIL="ops@example.com", ADMIN_PASSWORD="Str0ng-Adm1n-Passw0rd!", AUTO_CREATE_TABLES=False, RATE_LIMIT_ENABLED=True,
              MANUAL_BILLING_TELEGRAM_URL="https://t.me/anatova_support")
    assert production_problems(Settings(**ok, DATABASE_URL=NEON_DIRECT)) == []
    assert production_problems(Settings(**ok, DATABASE_URL=NEON_POOLED)) == []
    assert any("DATABASE_URL" in p for p in production_problems(Settings(**ok, DATABASE_URL="postgresql://anatova:anatova@localhost:5433/anatova")))  # the dev default is still caught after normalisation


def test_the_application_starts_in_production_with_a_neon_style_url():
    """Fresh interpreter (import-order and driver-selection bugs only show there): a bare postgresql:// URL must not need psycopg2."""
    env = {**os.environ, "ENVIRONMENT": "production", "SECRET_KEY": "s" * 48, "DATABASE_URL": NEON_DIRECT, "CORS_ORIGINS": "https://anatova-x.a.run.app",
           "FRONTEND_URL": "https://anatova-x.a.run.app", "BACKEND_URL": "https://anatova-x.a.run.app", "AUTO_CREATE_TABLES": "false", "RATE_LIMIT_ENABLED": "true",
           "ADMIN_EMAIL": "", "ADMIN_PASSWORD": "", "MANUAL_BILLING_TELEGRAM_URL": "https://t.me/anatova_support"}
    r = subprocess.run([sys.executable, "-c", "import app.main, app.db.session as s; print(s.engine.dialect.driver)"], cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stdout.strip().endswith("psycopg"), r.stderr[-500:]
