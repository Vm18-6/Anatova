"""Publish question bank_22, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0124'
down_revision = '0123'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_22')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
