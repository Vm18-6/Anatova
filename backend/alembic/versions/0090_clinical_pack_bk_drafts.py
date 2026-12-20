"""Stage three paired decisions in psoriatic arthritis, parathyroid assessment and endometriosis."""
import logging

from alembic import op
from app.seed.clinical_pack_bk_2026_12 import stage

revision = '0090'
down_revision = '0089'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BK drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
