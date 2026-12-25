"""Publish clinical case batch 07."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0141'
down_revision = '0140'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_07')


def downgrade() -> None:
    pass
