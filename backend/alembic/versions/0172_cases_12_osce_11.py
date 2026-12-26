"""Publish the sudden hearing loss case and hypoactive delirium station."""
from alembic import op

from app.seed.cases_bank import stage as stage_cases
from app.seed.osce_bank import stage as stage_osce

revision = '0172'
down_revision = '0171'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    stage_cases(bind, 'cases_12')
    stage_osce(bind, 'osce_11')


def downgrade() -> None:
    # Preserve any existing learner attempts.
    pass
