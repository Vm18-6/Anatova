from sqlalchemy import create_engine, delete, func, select
from sqlalchemy.orm import Session

from app.db.models import Question
from app.db.session import Base
from app.seed.clinical_pack_b_2026_12 import BATCH, LANGS, PACK, stage, stable_id, validate_pack
from app.seed.clinical_pilot_2026_12 import stage as stage_previous_pack
from app.seed.curriculum_2026_12 import ensure_outline
from app.seed.run import seed_curriculum


def test_pack_b_content_shape_and_stable_pairing():
    validate_pack()
    assert len(PACK) == 4
    assert len({stable_id(item['concept'], l) for item in PACK for l in LANGS}) == 8
    assert sorted({q['subject'] for q in PACK}) == ['cardiology', 'gastroenterology', 'nephrology-electrolytes', 'obstetrics-gynaecology']
    assert len({q['correct_key'] for q in PACK}) == 4


def test_pack_b_staging_is_idempotent_and_keeps_manual_or_reviewed_changes():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        seed_curriculum(session)
    with engine.begin() as c:
        stage_previous_pack(c)
        assert stage(c) == {q['subject']: 2 for q in PACK}
        question = Question.__table__
        rows = c.execute(select(question).where(question.c.id.in_([stable_id(item['concept'], lang) for item in PACK for lang in LANGS]))).mappings().all()
        assert len(rows) == 8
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


def test_pack_b_is_in_admin_drafts_not_learner_practice(client, admin, premium, db):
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
        for item in PACK:
            for lang in LANGS:
                identifier = stable_id(item['concept'], lang)
                response = client.post(f'/api/admin/questions/{identifier}/status', headers=admin_h, json={'status': 'approved'})
                assert response.status_code == 200
                learner = client.get(f'/api/questions/{identifier}', headers=learner_h).json()
                assert learner['status'] == 'approved' and learner['language'] == lang
                assert learner['stem'] == item[lang]['stem']
    finally:
        db.execute(delete(Question).where(Question.id.in_(ids)))
        db.commit()


def test_pack_b_stages_after_migrations_before_core_seed():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        ensure_outline(c)  # 0017, before the separate seed command
        stage_previous_pack(c)  # 0018
        assert stage(c) == {q['subject']: 2 for q in PACK}
        assert stage(c) == {}
    engine.dispose()


def test_pack_b_does_not_insert_half_a_pair_when_a_stem_collides():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        ensure_outline(c)
        item = PACK[0]
        question = Question.__table__
        c.execute(question.insert().values(id='existing-question', stem=item['en']['stem'], language='en',
                                           options=[], correct_key='A', status='approved'))
        result = stage(c)
        assert result['existing_stem_conflicts'] == 1
        assert not c.execute(select(question).where(question.c.id.in_([stable_id(item['concept'], lang) for lang in LANGS]))).first()
        assert c.execute(select(question.c.status).where(question.c.id == 'existing-question')).scalar_one() == 'approved'
    engine.dispose()
