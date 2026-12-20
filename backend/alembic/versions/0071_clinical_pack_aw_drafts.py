"""Stage four paired questions in renal, respiratory and obstetric acute care."""
import logging

from alembic import op
from app.seed.clinical_pack_aw_2026_12 import stage

revision = '0071'
down_revision = '0070'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AW drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
