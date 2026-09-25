"""security and performance: users.token_version, composite indexes

Revision ID: 0004
Revises: 0003
Create Date: 2026-09-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

INDEXES = [
    ("ix_conversation_user_updated", "conversations", ["user_id", "updated_at"]),
    ("ix_message_conv_created", "messages", ["conversation_id", "created_at"]),
    ("ix_flashcard_user_due", "flashcards", ["user_id", "due_at"]),
    ("ix_attempt_user_created", "question_attempts", ["user_id", "created_at"]),
    ("ix_attempt_user_question", "question_attempts", ["user_id", "question_id"]),
    ("ix_run_user_created", "research_runs", ["user_id", "created_at"]),
    ("ix_search_user_created", "search_history", ["user_id", "created_at"]),
    ("ix_session_user_started", "practice_sessions", ["user_id", "started_at"]),
    ("ix_source_lang_tier", "medical_sources", ["language", "authority_tier"]),
    ("ix_source_origin", "medical_sources", ["origin"]),
]


def upgrade() -> None:
    with op.batch_alter_table("users") as b:
        b.add_column(sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"))
    for name, table, cols in INDEXES:
        op.create_index(name, table, cols)


def downgrade() -> None:
    for name, table, _ in reversed(INDEXES):
        op.drop_index(name, table_name=table)
    with op.batch_alter_table("users") as b:
        b.drop_column("token_version")
