"""Publish clinical case batch 10."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0164'
down_revision = '0163'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_10')


def downgrade() -> None:
    pass
