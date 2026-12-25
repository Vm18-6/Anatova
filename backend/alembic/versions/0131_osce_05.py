"""Publish OSCE station batch 05."""
from alembic import op
from app.seed.osce_bank import stage

revision = '0131'
down_revision = '0130'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind(), 'osce_05')


def downgrade() -> None:
    pass
