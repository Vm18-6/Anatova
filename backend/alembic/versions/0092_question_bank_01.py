"""Publish question bank batch 01 (cardiology), bilingual."""
import logging

from alembic import op
from app.seed.question_bank import stage

revision = '0092'
down_revision = '0091'
branch_labels = None
depends_on = None


def upgrade() -> None:
    logging.getLogger('alembic.runtime.migration').info('Question bank 01 rows added: %s', stage(op.get_bind(), 'bank_01'))


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
