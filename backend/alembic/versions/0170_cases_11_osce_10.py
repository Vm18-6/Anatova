"""Publish case batch 11 and OSCE batch 10."""
from alembic import op
from app.seed.cases_bank import stage as stage_cases
from app.seed.osce_bank import stage as stage_osce

revision = '0170'
down_revision = '0169'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    stage_cases(bind, 'cases_11')
    stage_osce(bind, 'osce_10')


def downgrade() -> None:
    # Learners may already have attempts; do not delete the content.
    pass
