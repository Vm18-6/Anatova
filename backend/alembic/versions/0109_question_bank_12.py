"""Publish question bank_12, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0109'
down_revision = '0108'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_12')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
