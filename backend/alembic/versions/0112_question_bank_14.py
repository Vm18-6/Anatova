"""Publish question bank_14, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0112'
down_revision = '0111'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_14')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
