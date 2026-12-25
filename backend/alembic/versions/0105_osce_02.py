"""Publish OSCE station batch 02."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0105'
down_revision = '0104'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_02')


def downgrade() -> None:
    pass
