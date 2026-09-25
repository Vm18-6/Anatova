"""billing: provider subscriptions, payment customers, payment events

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONType = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    with op.batch_alter_table("subscriptions") as b:
        b.alter_column("status", existing_type=sa.String(length=15), type_=sa.String(length=20), existing_nullable=False)
        b.add_column(sa.Column("provider", sa.String(length=20), nullable=True))
        b.add_column(sa.Column("provider_customer_id", sa.String(length=80), nullable=True))
        b.add_column(sa.Column("provider_subscription_id", sa.String(length=80), nullable=True))
        b.add_column(sa.Column("price_id", sa.String(length=80), nullable=True))
        b.add_column(sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("grace_until", sa.DateTime(timezone=True), nullable=True))
        b.add_column(sa.Column("provider_updated_at", sa.DateTime(timezone=True), nullable=True))
        b.create_index("ix_subscriptions_provider_customer_id", ["provider_customer_id"])
        b.create_index("ix_subscriptions_provider_subscription_id", ["provider_subscription_id"])
        b.create_unique_constraint("uq_subscription_provider_sub", ["provider", "provider_subscription_id"])
    # legacy spelling
    op.execute("UPDATE subscriptions SET status='canceled' WHERE status='cancelled'")

    op.create_table(
        "payment_customers",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_customer_id", sa.String(length=80), nullable=False),
        sa.Column("email", sa.String(length=254), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "provider_customer_id", name="uq_payment_customer_provider_id"),
        sa.UniqueConstraint("user_id", "provider", name="uq_payment_customer_user_provider"),
    )
    op.create_index("ix_payment_customers_user_id", "payment_customers", ["user_id"])

    op.create_table(
        "payment_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("event_id", sa.String(length=120), nullable=False),
        sa.Column("event_type", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("outcome", sa.String(length=80), nullable=False),
        sa.Column("error", sa.Text(), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=True),
        sa.Column("subscription_id", sa.String(length=36), nullable=True),
        sa.Column("payload", JSONType, nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("provider", "event_id", name="uq_payment_event_provider_event"),
    )
    op.create_index("ix_payment_event_status", "payment_events", ["status", "received_at"])
    op.create_index("ix_payment_events_user_id", "payment_events", ["user_id"])


def downgrade() -> None:
    op.drop_table("payment_events")
    op.drop_table("payment_customers")
    with op.batch_alter_table("subscriptions") as b:
        b.drop_constraint("uq_subscription_provider_sub", type_="unique")
        b.drop_index("ix_subscriptions_provider_subscription_id")
        b.drop_index("ix_subscriptions_provider_customer_id")
        for c in ("provider_updated_at", "grace_until", "canceled_at", "cancel_at_period_end", "current_period_end", "current_period_start", "price_id", "provider_subscription_id", "provider_customer_id", "provider"):
            b.drop_column(c)
        b.alter_column("status", existing_type=sa.String(length=20), type_=sa.String(length=15), existing_nullable=False)
