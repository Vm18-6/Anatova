"""Stage two new bilingual respiratory and cardiology concepts."""
import logging

from alembic import op
from app.seed.clinical_pack_d_2026_12 import stage

revision = '0022'
down_revision = '0021'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack D drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
