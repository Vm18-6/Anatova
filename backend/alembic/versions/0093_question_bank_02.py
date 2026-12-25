"""Publish question bank batch 02 (heart failure), bilingual."""
import logging

from alembic import op
from app.seed.question_bank import stage

revision = '0093'
down_revision = '0092'
branch_labels = None
depends_on = None


def upgrade() -> None:
    logging.getLogger('alembic.runtime.migration').info('Question bank 02 rows added: %s', stage(op.get_bind(), 'bank_02'))


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
