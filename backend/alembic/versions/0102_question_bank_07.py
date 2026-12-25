"""Publish question bank batch 07, bilingual."""
import logging

from alembic import op
from app.seed.question_bank import stage

revision = '0102'
down_revision = '0101'
branch_labels = None
depends_on = None


def upgrade() -> None:
    logging.getLogger('alembic.runtime.migration').info('Question bank 04 rows added: %s', stage(op.get_bind(), 'bank_07'))


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
