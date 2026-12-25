"""Publish question bank_25, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0127'
down_revision = '0126'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_25')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
