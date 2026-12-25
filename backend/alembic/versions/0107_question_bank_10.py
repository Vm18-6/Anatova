"""Publish question bank_10, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0107'
down_revision = '0106'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_10')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
