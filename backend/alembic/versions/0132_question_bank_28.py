"""Publish question bank_28, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0132'
down_revision = '0131'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_28')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
