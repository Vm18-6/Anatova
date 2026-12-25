"""Publish clinical case batch 03."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0110'
down_revision = '0109'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_03')


def downgrade() -> None:
    pass
