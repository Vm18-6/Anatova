"""Stage an authored, bilingual elective consent OSCE simulation as a draft."""
from alembic import op
from app.seed.osce_elective_consent_2026_12 import stage

revision = '0066'
down_revision = '0065'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind())


def downgrade() -> None:
    # Preserve the station and its attempts if it was subsequently approved.
    pass
