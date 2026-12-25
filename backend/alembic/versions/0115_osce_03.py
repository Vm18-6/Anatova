"""Publish OSCE station batch 03."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0115'
down_revision = '0114'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_03')


def downgrade() -> None:
    pass
