"""Publish question bank_51, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0161'
down_revision = '0160'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_51')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
