from sqlalchemy import delete, select

from app.db.models import PracticeSession, Profile, Question, Topic
from app.seed.bilingual_pack import LANGS, stable_id
from app.seed.clinical_pack_c_2026_12 import BATCH, PACK, stage


def test_preferred_bilingual_variant_matches_catalog_count_and_keeps_the_english_fallback(client, premium, db):
    question = Question.__table__
    item = next(p for p in PACK if p['topic'] == 'venous-thrombosis')
    ids = {lang: stable_id(BATCH, item['concept'], lang) for lang in LANGS}
    all_ids = [stable_id(BATCH, pair['concept'], lang) for pair in PACK for lang in LANGS]
    stage(db.connection())
    target = db.scalar(select(Topic).where(Topic.slug == 'venous-thrombosis'))
    db.execute(question.update().where(question.c.id.in_(ids.values())).values(status='approved'))
    # This eligible legacy question has no concept_id and should never be collapsed.
    legacy = Question(stem='Independent DVT anatomy question', language='en', status='approved',
                      subject_id=target.subject_id, topic_id=target.id, options=[{'key': 'A', 'text': 'Option A'}], correct_key='A')
    db.add(legacy)
    profile = db.get(Profile, premium['id'])
    profile.language = 'en'
    db.commit()
    h = premium['headers']
    sessions = []
    try:
        catalogue = client.get('/api/subjects', headers=h, params={'lang': 'ru'}).json()['items']
        topic = next(t for s in catalogue for t in s['topics'] if t['id'] == target.id)
        assert topic['question_count'] == 2
        practice = dict(topic_id=target.id, count=20, preferred_language='ru')
        for mode in ('practice', 'adaptive'):
            r = client.post('/api/practice/sessions', headers=h, json={**practice, 'mode': mode}).json()
            sessions.append(r['id'])
            assert {q['id'] for q in r['questions']} == {ids['ru'], legacy.id}
        explicit = client.post('/api/practice/sessions', headers=h, json={**practice, 'mode': 'practice', 'language': 'en'}).json()
        sessions.append(explicit['id'])
        assert {q['id'] for q in explicit['questions']} == {ids['en'], legacy.id}
        db.refresh(profile)
        assert profile.language == 'en'  # choosing practice language is not a profile change
        profile.language = 'ru'
        db.commit()
        listing = client.get('/api/questions', headers=h, params={'topic_id': target.id}).json()
        assert listing['total'] == 2 and {q['id'] for q in listing['items']} == {ids['ru'], legacy.id}
        assert client.get(f"/api/questions/{ids['en']}", headers=h).status_code == 200
        db.execute(question.update().where(question.c.id == ids['ru']).values(status='draft'))
        db.commit()
        fallback = client.post('/api/practice/sessions', headers=h, json={**practice, 'mode': 'practice'}).json()
        sessions.append(fallback['id'])
        assert {q['id'] for q in fallback['questions']} == {ids['en'], legacy.id}
        assert client.get(f"/api/questions/{ids['ru']}", headers=h).status_code == 404
    finally:
        db.execute(delete(PracticeSession).where(PracticeSession.id.in_(sessions)))
        db.execute(delete(Question).where(Question.id.in_([*all_ids, legacy.id])))
        db.commit()
