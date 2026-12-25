"""Publish OSCE station batch 06."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0144'
down_revision = '0143'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_06')


def downgrade() -> None:
    pass
