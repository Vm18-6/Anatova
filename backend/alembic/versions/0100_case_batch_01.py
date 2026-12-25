"""Publish clinical case batch 01 (six cases)."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0100'
down_revision = '0099'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_01')


def downgrade() -> None:
    pass
