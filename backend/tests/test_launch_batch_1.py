"""Regression tests for the bilingual launch and the in-place clinical corrections."""
from sqlalchemy import create_engine, select
import pytest

from app.core.languages import ACTIVE_LANGUAGES
from app.db.models import ClinicalCase, ContentTranslation, OSCEStation, Profile, Question, Subject, Subscription
from app.db.session import Base
from app.seed.clinical_corrections_2026_12 import CONTENT, apply
from app.seed.curriculum_2026_12 import ensure_outline
from app.services import translate


def test_seed_corrections_keep_all_authored_records_with_the_same_answer(db):
    for item in CONTENT['mcq']:
        new_stem = item['changes'].get('stem', [item['stem'], item['stem']])[1]
        q = db.scalar(select(Question).where(Question.stem == new_stem, Question.language == item['language']))
        assert q.correct_key == item['correct_key'] and q.status == 'approved'
        assert q.references == [CONTENT['references'][item['group']]]
        assert q.explanation == item['changes']['explanation'][1]
        if 'option_B' in item['changes']:
            assert q.options[1]['text'] == item['changes']['option_B'][1]
    for en, ru in CONTENT['ru'].items():
        assert translate.valid_translation(en, ru, 'ru'), en
    case = db.scalar(select(ClinicalCase).where(ClinicalCase.title == CONTENT['paediatric_case']['title']))
    assert case.data['management']['references'][0]['url'] == CONTENT['paediatric_case']['reference']['url']
    station = db.scalar(select(OSCEStation).where(OSCEStation.title == CONTENT['osce']['title']))
    c11 = next(c for c in station.checklist if c['id'] == 'c11')
    assert c11 == CONTENT['osce']['after_check']
    assert all('hydrocortisone' not in group for group in c11['keywords'])


def test_data_update_is_nondestructive_and_idempotent():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with engine.begin() as c:
        correctables = CONTENT['mcq']
        qtable = Question.__table__
        for index, item in enumerate(correctables):
            old_option = item['changes'].get('option_B', ['Correct option'])[0]
            c.execute(qtable.insert().values(id=f'question-{index}', stem=item['stem'], language=item['language'], correct_key=item['correct_key'],
                                             explanation=item['changes']['explanation'][0], options=[{'key': 'A', 'text': 'Distractor'}, {'key': 'B', 'text': old_option}],
                                             references=[{'title': 'Independent prior citation', 'url': 'https://example.org'}], origin='seed', status='approved'))
        c.execute(qtable.insert().values(id='manual', stem=correctables[0]['stem'], language='en', correct_key='B', explanation='Leave authored edits alone', options=[], references=[], origin='admin', status='draft'))
        a = apply(c)
        b = apply(c)
        assert a['mcq'] == 9 and a['ru'] == len(CONTENT['ru'])
        assert b == dict.fromkeys(a, 0)
        same = c.execute(select(qtable).where(qtable.c.id == 'manual')).mappings().one()
        assert same['explanation'] == 'Leave authored edits alone' and same['status'] == 'draft'
        all_rows = c.execute(select(qtable).where(qtable.c.origin == 'seed')).mappings().all()
        assert len(all_rows) == 9 and all(row['status'] == 'approved' and len(row['references']) == 2 for row in all_rows)
        assert c.execute(select(ContentTranslation.__table__)).mappings().all()
        a = ensure_outline(c)
        b = ensure_outline(c)
        assert a[0] >= 12 and a[1] >= 75 and b == (0, 0)
        assert c.execute(select(Subject.__table__.c.slug)).scalars().all()
    engine.dispose()


def test_sources_preserve_exam_tags_and_only_reveal_after_answer(client, admin, premium, db):
    source = CONTENT['mcq'][0]
    row = db.scalar(select(Question).where(Question.stem == source['stem'], Question.language == 'en'))
    admin_h, learner_h = admin['headers'], premium['headers']
    initial = client.get('/api/questions', headers=learner_h, params={'exam': 'usmle-step1', 'q': row.stem}).json()['items']
    assert len(initial) == 1 and 'references' not in initial[0] and 'correct_key' not in initial[0]
    payload = {k: getattr(row, k) for k in ('stem', 'options', 'correct_key', 'explanation', 'status', 'language', 'references')}
    assert client.put(f'/api/admin/questions/{row.id}', headers=admin_h, json=payload).status_code == 200
    later = client.get('/api/questions', headers=learner_h, params={'exam': 'usmle-step1', 'q': row.stem}).json()['items']
    assert [q['id'] for q in later] == [row.id]
    feedback = client.post(f'/api/questions/{row.id}/answer', headers=learner_h, json={'selected_key': row.correct_key}).json()
    assert feedback['correct'] and feedback['references'] == row.references


def test_admin_plan_counts_exclude_admin_accounts(client, admin, premium, db):
    before = client.get('/api/admin/analytics', headers=admin['headers']).json()['users']['by_plan']
    sub = db.scalar(select(Subscription).where(Subscription.user_id == admin['id']))
    sub.plan = 'PREMIUM' if sub.plan != 'PREMIUM' else 'FREE'
    db.commit()
    after = client.get('/api/admin/analytics', headers=admin['headers']).json()['users']['by_plan']
    assert before == after


def test_catalog_marks_unpopulated_topics_and_preserves_topic_ids(client, premium):
    response = client.get('/api/subjects', params={'lang': 'ru'}, headers=premium['headers']).json()
    peds = next(s for s in response['items'] if s['slug'] == 'pediatrics')
    assert peds['name'] == 'Педиатрия' and peds['question_count'] == 0
    assert all(t['name_ru'] and t['question_count'] == 0 for t in peds['topics'])
    assert peds['guidance'][0]['url'].startswith('https://cr.minzdrav.gov.ru/')
    card = next(s for s in response['items'] if s['slug'] == 'cardiology')
    eng = next(s for s in client.get('/api/subjects', params={'lang': 'en'}, headers=premium['headers']).json()['items'] if s['slug'] == 'cardiology')
    assert eng['id'] == card['id'] and {t['id'] for t in card['topics']} == {t['id'] for t in eng['topics']}


@pytest.mark.skipif(set(ACTIVE_LANGUAGES) != {'en', 'ru'}, reason='run with ANATOVA_LEARNER_LANGUAGES=en,ru')
def test_default_launch_pauses_german_and_arabic_without_mutating_data(client, admin, premium, db):
    profile = db.get(Profile, premium['id'])
    profile.language = 'ar'
    db.commit()
    h = premium['headers']
    assert {e['code'] for e in client.get('/api/exams', headers=h).json()['items']} == {'usmle-step1', 'usmle-step2ck', 'medical-school'}
    assert {s['lang'] for s in client.get('/api/fsp/stations', headers=h).json()['items']} == {'ru'}
    assert client.get('/api/questions', params={'language':'de'}, headers=h).status_code == 422
    saved = db.scalar(select(Question).where(Question.language == 'ar'))
    assert client.get(f'/api/questions/{saved.id}', headers=h).status_code == 404
    assert any(q['language'] == 'ar' for q in client.get('/api/admin/questions', params={'limit': 100}, headers=admin['headers']).json()['items'])
    assert all(q['language'] == 'en' for q in client.get('/api/questions', headers=h).json()['items'])
    assert 'السكتة' not in client.get('/glossary/stroke').text and 'Schlaganfall' not in client.get('/glossary/stroke').text
    assert 'инсульт' in client.get('/glossary/stroke?lang=ru').text
    db.refresh(profile)
    assert profile.language == 'ar'
