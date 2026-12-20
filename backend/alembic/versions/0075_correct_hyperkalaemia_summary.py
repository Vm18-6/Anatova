"""Correct only the unchanged legacy ANATOVA hyperkalaemia emergency summary."""
from alembic import op
from sqlalchemy import column, select, table, update

from app.seed.hyperkalaemia_summary_2026_12 import AFTER, BEFORE, TITLE

revision = '0075'
down_revision = '0074'
branch_labels = None
depends_on = None


def correct_summary(connection) -> int:
    source = table('medical_sources', column('id'), column('title'), column('origin'))
    chunks = table('document_chunks', column('source_id'), column('text'), column('section'), column('token_count'))
    seeded = select(source.c.id).where(source.c.title == TITLE, source.c.origin == 'seed')
    # Keep IDs, citation links and the section's topical search vector. The passages are
    # on exactly the same subject. This constraint also preserves later editor changes.
    result = connection.execute(update(chunks).where(
        chunks.c.source_id.in_(seeded), chunks.c.section == 'Emergency treatment of hyperkalaemia',
        chunks.c.text == BEFORE,
    ).values(text=AFTER, token_count=max(1, len(AFTER) // 4)))
    return result.rowcount


def upgrade() -> None:
    correct_summary(op.get_bind())


def downgrade() -> None:
    # Do not restore misleading clinical copy or erase a later editorial change.
    pass
