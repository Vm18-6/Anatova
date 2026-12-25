"""Publish clinical case batch 02."""
from alembic import op
from app.seed.cases_bank import stage

revision = '0106'
down_revision = '0105'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'cases_02')


def downgrade() -> None:
    pass
