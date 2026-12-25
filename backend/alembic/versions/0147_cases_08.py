"""Publish clinical case batch 08."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0147'
down_revision = '0146'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_08')


def downgrade() -> None:
    pass
