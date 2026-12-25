"""Publish question bank_43, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0151'
down_revision = '0150'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_43')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
