"""Stage three paired decisions in diabetes, IPF and placental abruption."""
import logging

from alembic import op
from app.seed.clinical_pack_bi_2026_12 import stage

revision = '0088'
down_revision = '0087'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BI drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
