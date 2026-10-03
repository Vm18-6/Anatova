"""Bring the database schema to the latest Alembic revision from inside the application (opt-in with AUTO_MIGRATE=true).

For hosts without a pre-deploy step (Render's free plan): the service migrates itself before it serves traffic. Migrations here are written to
be backward compatible and idempotent at the revision level, and a single instance runs them, so a restart is always safe.
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config

logger = logging.getLogger("anatova")
ALEMBIC_DIR = Path(__file__).resolve().parents[2] / "alembic"


def upgrade_to_head() -> None:
    cfg = Config()  # no ini file: env.py then leaves the application's logging configuration alone
    cfg.set_main_option("script_location", str(ALEMBIC_DIR))
    logger.info("AUTO_MIGRATE: upgrading the database schema to the latest revision")
    command.upgrade(cfg, "head")
    logger.info("AUTO_MIGRATE: schema is up to date")
