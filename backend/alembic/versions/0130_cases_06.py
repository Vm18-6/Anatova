"""Publish clinical case batch 06."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0130'
down_revision = '0129'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_06')


def downgrade() -> None:
    pass
