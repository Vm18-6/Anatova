"""Publish clinical case batch 05."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0119'
down_revision = '0118'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_05')


def downgrade() -> None:
    pass
