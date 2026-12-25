"""Publish question bank_27, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0129'
down_revision = '0128'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_27')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
