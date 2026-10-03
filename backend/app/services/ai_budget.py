"""A platform-wide daily budget of AI calls (GLOBAL_DAILY_LLM_CALLS), shared by every instance through the database.

The per-user quotas bound one learner; this bounds the whole service, so a burst of sign-ups cannot exhaust a free-tier provider key or a paid
budget in one day. When the budget is spent the router raises AIUnavailable and the answer engine falls back to its extractive summary of the
retrieved sources, which needs no model. The counter fails open: a database hiccup must never take the AI away from everyone.
"""

from __future__ import annotations

import logging

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.db import session as dbsession
from app.db.models import GlobalUsage
from app.services.entitlements import usage_day

logger = logging.getLogger("anatova.ai")


def try_consume(amount: int = 1) -> bool:
    """Spend `amount` calls of today's budget. True when allowed (always, while no cap is set)."""
    cap = settings.GLOBAL_DAILY_LLM_CALLS
    if cap <= 0:
        return True
    day = usage_day()
    try:
        with dbsession.SessionLocal() as db:
            for _ in range(3):
                # one atomic conditional UPDATE, like the per-user quota: concurrent requests can neither overshoot the cap nor lose an increment
                if db.execute(update(GlobalUsage).where(GlobalUsage.day == day, GlobalUsage.count + amount <= cap).values(count=GlobalUsage.count + amount)).rowcount:
                    db.commit()
                    return True
                if db.scalar(select(GlobalUsage.day).where(GlobalUsage.day == day)):
                    db.rollback()
                    return False
                try:
                    db.add(GlobalUsage(day=day, count=amount))
                    db.commit()
                    return True
                except IntegrityError:  # another request created today's row first: loop and increment it
                    db.rollback()
            return False
    except Exception as e:  # noqa: BLE001
        logger.warning("AI budget counter unavailable, allowing the call: %s", e)
        return True


def used_today() -> int:
    try:
        with dbsession.SessionLocal() as db:
            row = db.get(GlobalUsage, usage_day())
            return row.count if row else 0
    except Exception:  # noqa: BLE001
        return 0
