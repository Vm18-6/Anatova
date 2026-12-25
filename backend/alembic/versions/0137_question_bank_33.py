"""Publish question bank_33, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0137'
down_revision = '0136'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_33')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
