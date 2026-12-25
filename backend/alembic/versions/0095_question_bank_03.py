"""Publish question bank batch 03 (STEMI), bilingual."""
import logging

from alembic import op
from app.seed.question_bank import stage

revision = '0095'
down_revision = '0094'
branch_labels = None
depends_on = None


def upgrade() -> None:
    logging.getLogger('alembic.runtime.migration').info('Question bank 03 rows added: %s', stage(op.get_bind(), 'bank_03'))


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
