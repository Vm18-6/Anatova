"""manual billing MVP: subscription request/review trail

Revision ID: 0006
Revises: 0005
Create Date: 2026-09-28
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: Union[str, None] = "0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "manual_subscription_requests",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("requested_plan", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("contact_channel", sa.String(length=20), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", sa.String(length=36), nullable=True),
        sa.Column("admin_note", sa.String(length=500), nullable=False),
        sa.Column("payment_reference", sa.String(length=120), nullable=False),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("activated_plan", sa.String(length=10), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_manual_subscription_requests_user_id", "manual_subscription_requests", ["user_id"])
    op.create_index("ix_manual_sub_req_user_plan_status", "manual_subscription_requests", ["user_id", "requested_plan", "status"])


def downgrade() -> None:
    op.drop_index("ix_manual_sub_req_user_plan_status", table_name="manual_subscription_requests")
    op.drop_index("ix_manual_subscription_requests_user_id", table_name="manual_subscription_requests")
    op.drop_table("manual_subscription_requests")
