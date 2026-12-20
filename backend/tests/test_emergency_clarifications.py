from sqlalchemy import create_engine, select

from app.db.models import Question
from app.db.session import Base
from app.seed.emergency_clarifications_2026_12 import PATCHES, apply, authored_fields, fingerprint
from app.seed.questions import LANG_SETS


def test_authored_bank_and_migration_answer_keys_match():
    indexed = {(lang, q[3]): q for lang, questions in LANG_SETS for q in questions}
    assert len(PATCHES) == 3 and {p['language'] for p in PATCHES} == {'en', 'ru'}
    for p in PATCHES:
        q = indexed[p['language'], p['after']['stem']]
        assert q[4] == p['after']['options'] and q[6] == p['after']['explanation']
        assert 'ABCDE'[q[5]] == p['correct_key']
        assert {'RU', 'UK'} <= {r['region'] for r in p['references']}


def test_migration_preserves_status_and_references_and_skips_manual_edits():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    q = Question.__table__
    with engine.begin() as c:
        for i, p in enumerate(PATCHES):
            row = authored_fields(p['before'])
            if i == 0:
                row['explanation'] = 'A manual edit to the original explanation.'
            key = p['correct_key']
            c.execute(q.insert().values(id=str(i), language=p['language'], status='approved', origin='seed',
                                        correct_key=key, difficulty=2, **row,
                                        references=[{'title': 'Existing external citation', 'url': 'https://example.org/'}],
                                        validation={'note': 'keep me', 'seed_hash': fingerprint(row, key, 2)}))
        assert apply(c) == {'updated': 2, 'skipped_edits': 1}
        assert apply(c) == {'updated': 0, 'skipped_edits': 1}
        for i, p in enumerate(PATCHES):
            row = c.execute(select(q).where(q.c.id == str(i))).mappings().one()
            assert row['status'] == 'approved' and row['correct_key'] == p['correct_key']
            assert row['references'][0]['title'] == 'Existing external citation'
            assert row['validation']['note'] == 'keep me'
            if i == 0:
                assert row['explanation'].startswith('A manual edit') and row['stem'] == p['before']['stem']
            else:
                assert {f: row[f] for f in p['after']} == authored_fields(p['after'])
                assert row['references'][1:] == p['references']
    engine.dispose()
