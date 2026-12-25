"""Name the Belarus protocols correctly in published question references."""
from alembic import op
from app.seed.question_bank import refresh_sources

revision = '0163'
down_revision = '0162'
branch_labels = None
depends_on = None


def upgrade() -> None:
    for batch in ('bank_46', 'bank_51'):
        refresh_sources(op.get_bind(), batch)


def downgrade() -> None:
    pass
