"""Stage three paired decisions in chemical eye injury, vitamin B12 deficiency and falls."""
import logging

from alembic import op
from app.seed.clinical_pack_bl_2026_12 import stage

revision = '0091'
down_revision = '0090'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BL drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
