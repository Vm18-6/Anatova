"""Test configuration.

Default run (`pytest`): hermetic — temp SQLite DB, local hashing embeddings, NO real LLM keys, NO network search.
Live run (`ANATOVA_LIVE=1 pytest -m live`): keeps the real provider keys from .env and talks to the real APIs.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Preserve legacy four-language feature coverage. Run the launch-specific tests
# with ANATOVA_LEARNER_LANGUAGES=en,ru as well.
os.environ.setdefault("ANATOVA_LEARNER_LANGUAGES", "en,ru,ar,de")

LIVE = os.environ.get("ANATOVA_LIVE") == "1"
_TMP = tempfile.mkdtemp(prefix="anatova_test_")

os.environ.update(
    ENVIRONMENT="test",
    DATABASE_URL=f"sqlite:///{Path(_TMP, 'test.db').as_posix()}",
    VECTOR_DATABASE_URL="",
    SECRET_KEY="test-secret-key-" + "x" * 40,
    RATE_LIMIT_ENABLED="false",
    AUTO_CREATE_TABLES="true",
    UPLOAD_DIR=str(Path(_TMP, "uploads")),
    ADMIN_EMAIL="",
    ADMIN_PASSWORD="",
    PAYMENTS_MODE="simulated",
    ALLOW_REGISTRATION="true",
    NEW_USER_TRIAL_DAYS="0",  # tests start on FREE unless they ask for the open-beta trial
    REFRESH_TOKEN_IN_BODY="true",  # the existing tests drive the refresh flow through the body; test_login_throttle covers the production default
    GROQ_TPM_LIMIT="0",  # the per-minute token budget is switched on only by the tests that exercise it
)
if not LIVE:
    for k in ("XAI_API_KEY", "GROQ_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "TAVILY_API_KEY", "BRAVE_API_KEY", "NCBI_API_KEY"):
        os.environ[k] = ""
    # billing contacts in a developer's .env must never reach the hermetic tests (they configure them explicitly)
    for k in ("MANUAL_BILLING_TELEGRAM_URL", "MANUAL_BILLING_WHATSAPP_URL", "MANUAL_BILLING_EMAIL", "MANUAL_PRICE_PRO", "MANUAL_PRICE_PREMIUM", "SUPPORT_TELEGRAM_URL",
              "FRONTEND_URL", "BACKEND_URL"):
        os.environ[k] = ""
    os.environ.update(OLLAMA_BASE_URL="http://127.0.0.1:9", EMBEDDING_PROVIDER="local", SEARCH_ENABLE_PUBMED="false", SEARCH_ENABLE_EUROPEPMC="false", SEARCH_PROVIDER="none", AI_FALLBACK_ORDER="xai,groq,gemini,anthropic,openai")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.ai import cache  # noqa: E402
from app.ai import embeddings as emb  # noqa: E402
from app.ai import providers as prov  # noqa: E402
from app.ai import router as llm  # noqa: E402
from app.core.config import settings  # noqa: E402
from app.core.ratelimit import limiter  # noqa: E402
from app.db import session as dbsession  # noqa: E402
from app.db.models import Profile, Subscription, User  # noqa: E402
from app.db.session import Base  # noqa: E402
from app.main import app  # noqa: E402
from app.rag import index as rag_index  # noqa: E402
from app.seed.run import run as run_seed  # noqa: E402

from tests.fakes import FakeLLM  # noqa: E402

PASSWORD = "Str0ng-Passw0rd!"


def pytest_configure(config):
    config.addinivalue_line("markers", "live: hits real external APIs (run with ANATOVA_LIVE=1)")


def pytest_collection_modifyitems(config, items):
    if LIVE:
        return
    skip = pytest.mark.skip(reason="live test: set ANATOVA_LIVE=1")
    for item in items:
        if "live" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(scope="session", autouse=True)
def _database():
    Base.metadata.create_all(dbsession.engine)
    run_seed(demo=False)
    yield


@pytest.fixture(autouse=True)
def _reset_state():
    limiter.reset()
    llm.registry.reset()
    emb.reset_embedder()
    cache.clear_memory()
    rag_index.invalidate()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def db():
    with dbsession.SessionLocal() as s:
        yield s


@pytest.fixture
def fake_llm(monkeypatch):
    """Replace the network providers with a deterministic in-process model (tests only)."""
    fake = FakeLLM()
    monkeypatch.setitem(prov.PROVIDERS, "ollama", fake)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "ollama")
    monkeypatch.setattr(settings, "AI_PROVIDER", "auto")
    llm.registry.reset()
    yield fake
    llm.registry.reset()


_counter = {"n": 0}


def make_user(client: TestClient, plan: str = "FREE", role: str = "student", language: str = "en", level: str = "student") -> dict:
    """Register a fresh user through the real API, then set plan/role directly in the DB. Returns headers + ids."""
    _counter["n"] += 1
    email = f"user{_counter['n']}_{os.urandom(3).hex()}@example.com"
    r = client.post("/api/auth/register", json={"email": email, "password": PASSWORD, "full_name": "Test User", "language": language, "level": level})
    assert r.status_code == 201, r.text
    data = r.json()
    uid = data["user"]["id"]
    with dbsession.SessionLocal() as s:
        u = s.get(User, uid)
        u.role = role
        sub = s.query(Subscription).filter_by(user_id=uid).one()
        sub.plan = plan
        sub.source = "admin"
        s.commit()
    return {"headers": {"Authorization": f"Bearer {data['access_token']}"}, "id": uid, "email": email, "refresh": data["refresh_token"]}


@pytest.fixture
def student(client):
    return make_user(client, "FREE")


@pytest.fixture
def pro(client):
    return make_user(client, "PRO")


@pytest.fixture
def premium(client):
    return make_user(client, "PREMIUM")


@pytest.fixture
def admin(client):
    return make_user(client, "PREMIUM", role="admin")


__all__ = ["Profile", "make_user", "PASSWORD"]
