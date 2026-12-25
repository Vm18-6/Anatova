"""Publish question bank_34, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0138'
down_revision = '0137'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_34')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
