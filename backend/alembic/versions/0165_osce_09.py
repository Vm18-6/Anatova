"""Publish OSCE station batch 09."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0165'
down_revision = '0164'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_09')


def downgrade() -> None:
    pass
