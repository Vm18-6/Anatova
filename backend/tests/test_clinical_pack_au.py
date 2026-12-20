from sqlalchemy import create_engine, delete, select

from app.db.models import Question
from app.db.session import Base
from app.seed.bilingual_pack import LANGS, stable_id, validate_pack
from app.seed.clinical_pack_au_2026_12 import BATCH, PACK, stage
from app.seed.curriculum_2026_12 import ensure_outline


def test_pack_au_is_paired_and_idempotent_on_a_fresh_database():
    validate_pack(PACK)
    assert {q['topic'] for q in PACK} == {'asthma-and-copd', 'sepsis', 'stroke'}
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        ensure_outline(c)
        assert stage(c) == {'emergency-medicine': 2, 'respiratory-medicine': 2, 'neurology': 2}
        assert stage(c) == {}
        by_id = {r.id: r for r in c.execute(select(Question.__table__))}
        assert len(by_id) == 6
        for item in PACK:
            for lang in LANGS:
                row = by_id[stable_id(BATCH, item['concept'], lang)]
                assert row.status == 'draft' and row.language == lang
                assert row.stem == item[lang]['stem'] and row.correct_key == item['correct_key']
                assert row.references == item['references'] and row.subject_id and row.topic_id
    engine.dispose()


def test_pack_au_visible_only_after_ordinary_admin_approval(client, admin, premium, db):
    ids = [stable_id(BATCH, item['concept'], lang) for item in PACK for lang in LANGS]
    stage(db.connection())
    db.commit()
    try:
        for identifier in ids:
            assert client.get(f'/api/questions/{identifier}', headers=premium['headers']).status_code == 404
            approved = client.post(f'/api/admin/questions/{identifier}/status', headers=admin['headers'], json={'status': 'approved'})
            assert approved.status_code == 200
            assert client.get(f'/api/questions/{identifier}', headers=premium['headers']).json()['status'] == 'approved'
    finally:
        db.execute(delete(Question).where(Question.id.in_(ids)))
        db.commit()


def test_adult_sepsis_source_migration_preserves_draft_status_answers_and_bilingual_ids():
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path
    from sqlalchemy import update

    path = Path(__file__).parents[1] / 'alembic' / 'versions' / '0070_correct_adult_sepsis_source.py'
    spec = spec_from_file_location('adult_sepsis_source_migration', path)
    edit = module_from_spec(spec)
    spec.loader.exec_module(edit)
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        ensure_outline(c)
        stage(c)
        q = Question.__table__
        ids = [stable_id(BATCH, edit.CONCEPT, lang) for lang in LANGS]
        rows = list(c.execute(select(q).where(q.c.id.in_(ids))).mappings())
        for row in rows:
            c.execute(update(q).where(q.c.id == row['id']).values(references=[{'url': edit.OLD_URL}, row['references'][1]]))
        assert edit.replace_adult_source(c) == 2 and edit.replace_adult_source(c) == 0
        before = {r['id']: {k: v for k, v in r.items() if k != 'updated_at'} for r in rows}
        after = {r['id']: {k: v for k, v in r.items() if k != 'updated_at'} for r in c.execute(select(q).where(q.c.id.in_(ids))).mappings()}
        assert after == before
    engine.dispose()
