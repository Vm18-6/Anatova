"""Publish OSCE station batch 01 (six stations)."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0101'
down_revision = '0100'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_01')


def downgrade() -> None:
    pass
