"""Publish question bank_50, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0158'
down_revision = '0157'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_50')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
