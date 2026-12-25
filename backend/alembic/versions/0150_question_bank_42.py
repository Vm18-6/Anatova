"""Publish question bank_42, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0150'
down_revision = '0149'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_42')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
