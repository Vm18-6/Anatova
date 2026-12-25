"""Publish question bank batch 04 (USMLE style), bilingual."""
import logging

from alembic import op
from app.seed.question_bank import stage

revision = '0096'
down_revision = '0095'
branch_labels = None
depends_on = None


def upgrade() -> None:
    logging.getLogger('alembic.runtime.migration').info('Question bank 04 rows added: %s', stage(op.get_bind(), 'bank_04'))


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
