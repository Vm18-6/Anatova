"""Stage an authored, bilingual primary postpartum haemorrhage OSCE simulation as a draft."""
from alembic import op
from app.seed.osce_postpartum_first_response_2026_12 import stage

revision = '0073'
down_revision = '0072'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind())


def downgrade() -> None:
    # Preserve the station and its attempts if it was subsequently approved.
    pass
