"""Publish question bank_47, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0155'
down_revision = '0154'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_47')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
