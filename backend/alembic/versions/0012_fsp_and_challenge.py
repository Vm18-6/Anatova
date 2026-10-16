"""German interview practice attempts and the weekly challenge

Revision ID: 0012
Revises: 0011
Create Date: 2026-10-16
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: Union[str, None] = "0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _json():
    return sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "fsp_attempts",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("station_id", sa.String(length=60), nullable=False),
        sa.Column("answers", _json(), nullable=False),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fsp_attempts_user_id", "fsp_attempts", ["user_id"])
    op.create_index("ix_fsp_user_station", "fsp_attempts", ["user_id", "station_id"])
    op.create_table(
        "challenge_weeks",
        sa.Column("week_key", sa.String(length=10), nullable=False),
        sa.Column("question_ids", _json(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("week_key"),
    )
    op.create_table(
        "challenge_entries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("week_key", sa.String(length=10), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("nickname", sa.String(length=30), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("correct", sa.Integer(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("time_s", sa.Integer(), nullable=False),
        sa.Column("answers", _json(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("week_key", "user_id", name="uq_challenge_week_user"),
    )
    op.create_index("ix_challenge_entries_user_id", "challenge_entries", ["user_id"])
    op.create_index("ix_challenge_rank", "challenge_entries", ["week_key", "correct"])


def downgrade() -> None:
    op.drop_index("ix_challenge_rank", table_name="challenge_entries")
    op.drop_index("ix_challenge_entries_user_id", table_name="challenge_entries")
    op.drop_table("challenge_entries")
    op.drop_table("challenge_weeks")
    op.drop_index("ix_fsp_user_station", table_name="fsp_attempts")
    op.drop_index("ix_fsp_attempts_user_id", table_name="fsp_attempts")
    op.drop_table("fsp_attempts")
