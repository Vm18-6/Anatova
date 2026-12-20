"""Stage four paired questions on GI bleeding, hyperkalaemia and paediatric fever."""
import logging

from alembic import op
from app.seed.clinical_pack_ay_2026_12 import stage

revision = '0076'
down_revision = '0075'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AY drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
