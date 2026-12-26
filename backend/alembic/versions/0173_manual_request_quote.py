"""Record the daily quote a learner saw on a manual subscription request (nullable; unused unless DAILY_FX_PRICING)."""
import sqlalchemy as sa
from alembic import op

revision = '0173'
down_revision = '0172'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('manual_subscription_requests', sa.Column('quote_currency', sa.String(3), nullable=True))
    op.add_column('manual_subscription_requests', sa.Column('quote_amount', sa.Integer(), nullable=True))
    op.add_column('manual_subscription_requests', sa.Column('quote_rate_date', sa.String(10), nullable=True))


def downgrade() -> None:
    for name in ('quote_rate_date', 'quote_amount', 'quote_currency'):
        op.drop_column('manual_subscription_requests', name)
