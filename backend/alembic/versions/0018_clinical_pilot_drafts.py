"""Stage six bilingual clinical concepts for clinician review.

Revision ID: 0018
Revises: 0017
"""
import logging
from alembic import op
from app.seed.clinical_pilot_2026_12 import stage

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade() -> None:
    inserted = stage(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Bilingual clinical pilot drafts staged: %s', inserted)


def downgrade() -> None:
    # Do not delete a draft a clinician may already have edited or signed off.
    pass
