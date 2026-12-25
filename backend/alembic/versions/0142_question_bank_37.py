"""Publish question bank_37, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0142'
down_revision = '0141'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_37')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
