"""Publish the thunderclap headache case and the SBAR result hand-off station."""
from alembic import op

from app.seed.cases_bank import stage as stage_cases
from app.seed.osce_bank import stage as stage_osce

revision = '0176'
down_revision = '0175'
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    stage_cases(bind, 'cases_13')
    stage_osce(bind, 'osce_12')


def downgrade() -> None:
    # Preserve any existing learner attempts.
    pass
