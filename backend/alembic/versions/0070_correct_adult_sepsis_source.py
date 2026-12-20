"""Replace an out-of-scope postpartum source on an adult sepsis practice pair."""
import logging

from alembic import op
from sqlalchemy import select, update

from app.db.models import Question
from app.seed.bilingual_pack import LANGS, stable_id
from app.seed.clinical_pack_au_2026_12 import BATCH, PACK

revision = '0070'
down_revision = '0069'
branch_labels = None
depends_on = None

CONCEPT = 'emergency-medicine-sepsis-reassess-after-fluid-bolus'
OLD_URL = 'https://www.consultant.ru/document/cons_doc_LAW_481530/c852cbf4e1b6b98f659f54e9138936da25ccd879/'


def replace_adult_source(connection) -> int:
    ref = next(x for x in PACK if x['concept'] == CONCEPT)['references'][0]
    q = Question.__table__
    ids = [stable_id(BATCH, CONCEPT, lang) for lang in LANGS]
    changed = 0
    for row in connection.execute(select(q.c.id, q.c.references).where(q.c.id.in_(ids))).mappings():
        old = row['references'] or []
        if not any(isinstance(x, dict) and x.get('url') == OLD_URL for x in old):
            continue
        new = [ref if isinstance(x, dict) and x.get('url') == OLD_URL else x for x in old]
        connection.execute(update(q).where(q.c.id == row['id']).values(references=new))
        changed += 1
    return changed


def upgrade() -> None:
    changed = replace_adult_source(op.get_bind())
    logging.getLogger('alembic.runtime.migration').info('Adult sepsis source corrected on %s language rows', changed)


def downgrade() -> None:
    # Never restore an out-of-scope citation.
    pass
