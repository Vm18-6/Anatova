"""Publish question bank_17, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0117'
down_revision = '0116'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_17')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
