"""Publish question bank_52, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0162'
down_revision = '0161'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_52')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
