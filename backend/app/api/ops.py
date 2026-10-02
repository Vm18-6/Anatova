"""Operational endpoints: liveness, readiness and Prometheus-style metrics."""

from __future__ import annotations

import hmac
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.observability import metrics
from app.db import session as dbsession
from app.db.session import get_db

router = APIRouter(tags=["ops"])

REQUIRED_TABLES = ("users", "subscriptions", "medical_sources", "manual_subscription_requests")


def expected_head() -> str | None:
    """Newest Alembic revision shipped with this build (None when the migration scripts are not available)."""
    try:
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        ini = Path(__file__).resolve().parents[2] / "alembic.ini"
        if not ini.exists():
            return None
        cfg = Config(str(ini))
        cfg.set_main_option("script_location", str(ini.parent / "alembic"))
        return ScriptDirectory.from_config(cfg).get_current_head()
    except Exception:  # noqa: BLE001
        return None


@router.get("/health/live")
def live():
    """The process is up (no dependency checks: an orchestrator restarts the container when this fails)."""
    return {"status": "alive"}


@router.get("/health/ready")
def ready(db: Session = Depends(get_db)):
    """Ready to serve traffic: the database answers and the schema matches this build. Answers 503 otherwise."""
    problems: list[str] = []
    try:
        db.execute(text("SELECT 1"))
        insp = inspect(db.get_bind())
        missing = [t for t in REQUIRED_TABLES if not insp.has_table(t)]
        if missing:
            problems.append(f"missing tables: {', '.join(missing)} (run `alembic upgrade head`)")
        elif insp.has_table("alembic_version"):
            head, current = expected_head(), db.execute(text("SELECT version_num FROM alembic_version")).scalar()
            if head and current != head:
                problems.append(f"database schema is at revision {current}, this build expects {head} (run `alembic upgrade head`)")
    except Exception as e:  # noqa: BLE001
        problems.append(f"database unavailable ({type(e).__name__})")
    if problems:
        raise HTTPException(503, {"status": "not_ready", "problems": problems})
    return {"status": "ready", "database": db.get_bind().dialect.name}


@router.get("/metrics", response_class=PlainTextResponse)
def metrics_endpoint(request: Request):
    """Prometheus text format. Disabled unless METRICS_TOKEN is set; scrape with `Authorization: Bearer <token>`."""
    token = settings.METRICS_TOKEN
    if not token:
        raise HTTPException(404, "Not found")
    given = request.headers.get("authorization", "")
    if not hmac.compare_digest(given, f"Bearer {token}"):
        raise HTTPException(401, "Unauthorized", headers={"WWW-Authenticate": "Bearer"})
    return metrics.render()


__all__ = ["router", "dbsession"]
