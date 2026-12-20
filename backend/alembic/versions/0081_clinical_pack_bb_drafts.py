"""Stage three paired escalation decisions in hypertension, child shock and new low filtration."""
import logging

from alembic import op
from app.seed.clinical_pack_bb_2026_12 import stage

revision = '0081'
down_revision = '0080'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BB drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
