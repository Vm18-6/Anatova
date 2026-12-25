"""Publish clinical case batch 04."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0114'
down_revision = '0113'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_04')


def downgrade() -> None:
    pass
