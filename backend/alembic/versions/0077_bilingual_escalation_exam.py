"""Stage an inactive bilingual acute-care escalation block."""
from alembic import op
from app.seed.escalation_exam_2026_12 import stage

revision = '0077'
down_revision = '0076'
branch_labels = None
depends_on = None


def upgrade() -> None:
    stage(op.get_bind())


def downgrade() -> None:
    # Administrators may have activated it or learners may have used it; preserve both.
    pass
