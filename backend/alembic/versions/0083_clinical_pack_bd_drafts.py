"""Stage three paired acute endocrine, surgical and valve decisions."""
import logging

from alembic import op
from app.seed.clinical_pack_bd_2026_12 import stage

revision = '0083'
down_revision = '0082'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BD drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
