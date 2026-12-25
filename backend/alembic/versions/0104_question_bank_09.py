"""Publish question bank_09, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0104'
down_revision = '0103'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_09')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
