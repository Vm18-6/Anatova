"""Stage bilingual questions on sepsis reassessment, asthma control and safe swallowing after stroke."""
import logging

from alembic import op
from app.seed.clinical_pack_au_2026_12 import stage

revision = '0067'
down_revision = '0066'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AU drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
