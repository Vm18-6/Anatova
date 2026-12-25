"""Publish question bank_36, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0140'
down_revision = '0139'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_36')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
