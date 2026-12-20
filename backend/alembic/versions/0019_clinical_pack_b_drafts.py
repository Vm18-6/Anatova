"""Stage four new bilingual clinical concepts for editorial approval.

Revision ID: 0019
Revises: 0018
"""
import logging
from alembic import op
from app.seed.clinical_pack_b_2026_12 import stage

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pack B drafts staged: %s', inserted)


def downgrade() -> None:
    # Do not delete a draft a clinician may already have edited or signed off.
    pass
