"""Clarify the calcium and thrombolysis decisions in the authored bank."""
import logging

from alembic import op
from app.seed.emergency_clarifications_2026_12 import apply

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    result = apply(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Emergency editorial clarifications: %s', result)


def downgrade() -> None:
    # Keep the safety wording and evidence, and preserve subsequent manual edits.
    pass
