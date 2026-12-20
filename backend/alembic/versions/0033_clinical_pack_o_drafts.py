"""Stage first bilingual practice questions for three unpopulated topics."""
import logging

from alembic import op
from app.seed.clinical_pack_o_2026_12 import stage

revision = '0033'
down_revision = '0032'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack O drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
