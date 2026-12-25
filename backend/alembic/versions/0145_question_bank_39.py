"""Publish question bank_39, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0145'
down_revision = '0144'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_39')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
