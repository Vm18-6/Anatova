"""Publish question bank_35, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0139'
down_revision = '0138'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_35')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
