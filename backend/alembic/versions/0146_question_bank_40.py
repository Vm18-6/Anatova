"""Publish question bank_40, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0146'
down_revision = '0145'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_40')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
