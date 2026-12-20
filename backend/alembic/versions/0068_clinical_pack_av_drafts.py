"""Stage sourced bilingual depth questions on atrial fibrillation and eclampsia."""
import logging

from alembic import op
from app.seed.clinical_pack_av_2026_12 import stage

revision = '0068'
down_revision = '0067'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AV drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
