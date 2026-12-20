"""Stage three paired decisions in infected obstruction, cholangitis and delirium."""
import logging

from alembic import op
from app.seed.clinical_pack_bf_2026_12 import stage

revision = '0085'
down_revision = '0084'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BF drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
