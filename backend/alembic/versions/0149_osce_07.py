"""Publish OSCE station batch 07."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0149'
down_revision = '0148'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_07')


def downgrade() -> None:
    pass
