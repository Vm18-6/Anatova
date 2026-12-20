"""Stage four paired questions in neurological, obstetric and respiratory emergencies."""
import logging

from alembic import op
from app.seed.clinical_pack_ax_2026_12 import stage

revision = '0074'
down_revision = '0073'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AX drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
