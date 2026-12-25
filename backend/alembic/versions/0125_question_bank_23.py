"""Publish question bank_23, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0125'
down_revision = '0124'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_23')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
