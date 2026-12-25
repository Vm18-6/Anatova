"""Re-quote banks 05 and 06 from the official recommendation text instead of a mirror site's summary."""
from alembic import op
from app.seed.question_bank import refresh_sources

revision = '0099'
down_revision = '0098'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for batch in ('bank_05', 'bank_06'):
        refresh_sources(op.get_bind(), batch)


def downgrade() -> None:
    pass
