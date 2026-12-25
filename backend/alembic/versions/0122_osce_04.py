"""Publish OSCE station batch 04."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0122'
down_revision = '0121'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_04')


def downgrade() -> None:
    pass
