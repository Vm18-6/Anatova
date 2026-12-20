"""Stage three paired decisions in hyponatraemia, neutropenic sepsis, and possible neonatal cholestasis."""
import logging

from alembic import op
from app.seed.clinical_pack_bc_2026_12 import stage

revision = '0082'
down_revision = '0081'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BC drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
