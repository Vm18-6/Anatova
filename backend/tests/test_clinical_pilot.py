from sqlalchemy import create_engine, delete, func, select

from app.db.models import Question
from app.db.session import Base
from app.seed.clinical_pilot_2026_12 import BATCH, LANGS, PACK, stage, stable_id, validate_pack
from app.seed.curriculum_2026_12 import ensure_outline


def test_pilot_content_shape_and_stable_pairing():
    validate_pack()
    assert len(PACK) == 6
    assert len({stable_id(item['concept'], l) for item in PACK for l in LANGS}) == 12
    assert sorted({q['subject'] for q in PACK}) == ['obstetrics-gynaecology', 'pediatrics', 'psychiatry']
    assert len({q['correct_key'] for q in PACK}) == 4


def test_staging_is_idempotent_and_keeps_manual_or_reviewed_changes():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        ensure_outline(c)
        assert stage(c) == {'pediatrics': 4, 'obstetrics-gynaecology': 4, 'psychiatry': 4}
        question = Question.__table__
        rows = c.execute(select(question)).mappings().all()
        assert len(rows) == 12
        for row in rows:
            assert row['status'] == 'draft' and row['validation']['editorial_batch'] == BATCH
            assert row['validation']['review_status'] == 'medical_review_required'
            assert len(row['references']) == 2 and {r['region'] for r in row['references']} == {'RU', 'UK'}
            assert row['subject_id'] and row['topic_id']
        first = rows[0]['id']
        c.execute(question.update().where(question.c.id == first).values(explanation='Clinician-edited explanation', status='approved'))
        assert stage(c) == {}
        q = c.execute(select(question).where(question.c.id == first)).mappings().one()
        assert q['status'] == 'approved' and q['explanation'] == 'Clinician-edited explanation'
    engine.dispose()


def test_pilot_is_in_admin_drafts_not_learner_practice(client, admin, premium, db):
    ids = [stable_id(item['concept'], l) for item in PACK for l in LANGS]
    before = db.scalar(select(func.count()).select_from(Question).where(Question.status == 'approved'))
    stage(db.connection())
    db.commit()
    try:
        assert db.scalar(select(func.count()).select_from(Question).where(Question.status == 'approved')) == before
        admin_h, learner_h = admin['headers'], premium['headers']
        for item in PACK:
            for lang in LANGS:
                identifier = stable_id(item['concept'], lang)
                assert client.get(f'/api/questions/{identifier}', headers=learner_h).status_code == 404
            query = client.get('/api/admin/questions', params={'q': item['en']['stem'][:40], 'status': 'draft'}, headers=admin_h).json()
            assert any(q['id'] == stable_id(item['concept'], 'en') for q in query['items'])
    finally:
        db.execute(delete(Question).where(Question.id.in_(ids)))
        db.commit()
