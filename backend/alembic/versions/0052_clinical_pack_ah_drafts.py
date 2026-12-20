"""Stage first bilingual practice questions for 3 unpopulated topics."""
import logging

from alembic import op
from app.seed.clinical_pack_ah_2026_12 import stage

revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AH drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
