"""Stage an authored, bilingual adult syncope red-flags OSCE simulation as a draft."""
from alembic import op
from app.seed.osce_syncope_red_flags_2026_12 import stage

revision = '0078'
down_revision = '0077'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind())


def downgrade() -> None:
    # Preserve the station and its attempts if it was subsequently approved.
    pass
