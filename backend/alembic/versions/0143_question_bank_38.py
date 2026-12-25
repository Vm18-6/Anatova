"""Publish question bank_38, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0143'
down_revision = '0142'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_38')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
