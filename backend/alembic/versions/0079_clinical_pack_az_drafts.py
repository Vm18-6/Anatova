"""Stage four paired decision questions in adult and paediatric care."""
import logging

from alembic import op
from app.seed.clinical_pack_az_2026_12 import stage

revision = '0079'
down_revision = '0078'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack AZ drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
