"""Publish OSCE station batch 08."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0160'
down_revision = '0159'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_08')


def downgrade() -> None:
    pass
