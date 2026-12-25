"""Publish question bank_31, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0135'
down_revision = '0134'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_31')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
