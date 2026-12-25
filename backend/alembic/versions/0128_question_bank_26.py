"""Publish question bank_26, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0128'
down_revision = '0127'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_26')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
