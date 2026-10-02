"""Google sign-in, verified email flag, profile university and avatar

Revision ID: 0008
Revises: 0007
Create Date: 2026-10-02
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: Union[str, None] = "0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("google_sub", sa.String(length=64), nullable=True))
        b.add_column(sa.Column("password_set", sa.Boolean(), nullable=False, server_default=sa.true()))
        b.add_column(sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.false()))
        b.create_index("ix_users_google_sub", ["google_sub"], unique=True)
    with op.batch_alter_table("profiles") as b:
        b.add_column(sa.Column("university", sa.String(length=120), nullable=False, server_default=""))
        b.add_column(sa.Column("avatar_url", sa.String(length=500), nullable=False, server_default=""))


def downgrade() -> None:
    with op.batch_alter_table("profiles") as b:
        b.drop_column("avatar_url")
        b.drop_column("university")
    with op.batch_alter_table("users") as b:
        b.drop_index("ix_users_google_sub")
        b.drop_column("email_verified")
        b.drop_column("password_set")
        b.drop_column("google_sub")
