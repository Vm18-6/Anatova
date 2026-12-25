"""Publish question bank_44, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0152'
down_revision = '0151'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_44')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
