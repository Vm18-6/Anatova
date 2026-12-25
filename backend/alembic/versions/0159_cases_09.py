"""Publish clinical case batch 09."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0159'
down_revision = '0158'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_09')


def downgrade() -> None:
    pass
