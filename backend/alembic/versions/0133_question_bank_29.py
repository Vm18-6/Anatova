"""Publish question bank_29, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0133'
down_revision = '0132'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_29')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
