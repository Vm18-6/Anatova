"""Stage three paired decisions in MS, diabetic retinopathy and renal replacement."""
import logging

from alembic import op
from app.seed.clinical_pack_bj_2026_12 import stage

revision = '0089'
down_revision = '0088'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack BJ drafts staged: %s', inserted)


def downgrade() -> None:
    # A draft or an approved record may already have been edited in production.
    pass
