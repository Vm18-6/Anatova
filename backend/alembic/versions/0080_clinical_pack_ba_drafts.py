"""Stage two paired acute pancreatitis and antithyroid drug safety decisions."""
import logging

from alembic import op
from app.seed.clinical_pack_ba_2026_12 import stage

revision = '0080'
down_revision = '0079'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BA drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
