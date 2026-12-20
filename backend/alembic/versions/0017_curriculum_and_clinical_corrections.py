"""Add the clinical curriculum outline and apply targeted editorial corrections.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import logging

from app.seed.clinical_corrections_2026_12 import apply
from app.seed.curriculum_2026_12 import ensure_outline

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    connection = op.get_bind()
    subjects, topics = ensure_outline(connection)
    corrected = apply(connection)
    logging.getLogger('alembic.runtime.migration').info(
        'Editorial update: %d new subjects, %d new topics, %s', subjects, topics, corrected,
    )


def downgrade() -> None:
    # Data-only migration. Do not remove topics which could now have questions,
    # or revert a safety correction when switching back to an earlier app.
    pass
