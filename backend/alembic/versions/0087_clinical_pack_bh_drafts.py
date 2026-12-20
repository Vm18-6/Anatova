"""Stage three paired decisions in open fractures, gestational diabetes and renal colic."""
import logging

from alembic import op
from app.seed.clinical_pack_bh_2026_12 import stage

revision = '0087'
down_revision = '0086'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BH drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
