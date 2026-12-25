"""Publish question bank_16, bilingual."""
from alembic import op
from app.seed.question_bank import stage

revision = '0116'
down_revision = '0115'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'bank_16')


def downgrade() -> None:
    # Published questions may have attempts or edits; keep them.
    pass
