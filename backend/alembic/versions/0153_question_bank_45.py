"""Publish question bank_45, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0153'
down_revision = '0152'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_45')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
