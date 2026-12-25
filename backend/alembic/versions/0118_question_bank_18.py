"""Publish question bank_18, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0118'
down_revision = '0117'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_18')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
