"""source metadata: updated_date, country, source_kind (multilingual medical sources)

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("medical_sources") as b:
        b.add_column(sa.Column("updated_date", sa.String(length=20), nullable=False, server_default=""))
        b.add_column(sa.Column("country", sa.String(length=8), nullable=False, server_default=""))
        b.add_column(sa.Column("source_kind", sa.String(length=20), nullable=False, server_default="other"))
    # backfill kind/country for existing rows from the domain registry
    from app.research.source_registry import classify_source

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, url, origin FROM medical_sources")).all()
    for sid, url, origin in rows:
        c = classify_source(url or "")
        if origin in ("pubmed", "europepmc", "openalex"):  # same rule as research.repo.classify_record
            kind = "journal"
        elif origin == "who_iris":
            kind = "government"
        elif origin == "seed":
            kind = "reference"
        else:
            kind = c.kind if c.matched else "other"
        bind.execute(sa.text("UPDATE medical_sources SET source_kind=:k, country=:c WHERE id=:i"), {"k": kind, "c": c.country, "i": sid})


def downgrade() -> None:
    with op.batch_alter_table("medical_sources") as b:
        b.drop_column("source_kind")
        b.drop_column("country")
        b.drop_column("updated_date")
