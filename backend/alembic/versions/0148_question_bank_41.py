"""Publish question bank_41, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0148'
down_revision = '0147'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_41')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
