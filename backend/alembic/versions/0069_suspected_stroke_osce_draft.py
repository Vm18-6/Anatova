"""Stage an authored, bilingual suspected stroke OSCE simulation as a draft."""
from alembic import op
from app.seed.osce_suspected_stroke_2026_12 import stage

revision = '0069'
down_revision = '0068'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind())


def downgrade() -> None:
    # Preserve the station and its attempts if it was subsequently approved.
    pass
