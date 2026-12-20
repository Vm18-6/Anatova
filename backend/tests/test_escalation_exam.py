from sqlalchemy import update

from app.core.languages import ESCALATION_EXAM
from app.db.models import Exam, Question
from app.seed import clinical_pack_av_2026_12, clinical_pack_aw_2026_12, clinical_pack_ax_2026_12
from app.seed.escalation_exam_2026_12 import EXAM_ID, MEMBERS, stage
from app.seed.acute_care_exam_2026_12 import MEMBERS as FIRST_EXAM_MEMBERS
from app.seed.bilingual_pack import LANGS, stable_id


def test_escalation_exam_stages_unique_concepts_and_gates_language_and_visibility(client, premium, db):
    assert set(MEMBERS).isdisjoint(FIRST_EXAM_MEMBERS)
    h = premium['headers']
    for pack in (clinical_pack_av_2026_12, clinical_pack_aw_2026_12, clinical_pack_ax_2026_12):
        pack.stage(db.connection())
    assert stage(db.connection()) == 12
    assert stage(db.connection()) == 0
    db.commit()

    def exams(lang):
        return {e['code']: e for e in client.get('/api/exams', headers=h, params={'lang': lang}).json()['items']}

    assert ESCALATION_EXAM not in exams('en')
    all_ids = [stable_id(f'clinical-pack-2026-12-{batch}', concept, lang) for batch, concept in MEMBERS for lang in LANGS]
    db.execute(update(Question).where(Question.id.in_(all_ids)).values(status='approved'))
    db.get(Exam, EXAM_ID).active = True
    db.commit()
    try:
        for lang in LANGS:
            assert exams(lang)[ESCALATION_EXAM]['question_count'] == 6
            listed = client.get('/api/questions', headers=h, params={'exam': ESCALATION_EXAM, 'language': lang}).json()
            assert listed['total'] == 6 and {q['language'] for q in listed['items']} == {lang}
            result = client.post('/api/practice/sessions', headers=h, json={'mode': 'exam', 'exam_code': ESCALATION_EXAM, 'language': lang, 'count': 6})
            assert result.status_code == 201, result.text
            payload = result.json()
            assert payload['time_limit_s'] == 9 * 60
            assert {q['id'] for q in payload['questions']} == {stable_id(f'clinical-pack-2026-12-{batch}', concept, lang) for batch, concept in MEMBERS}
            assert all('correct_key' not in q and 'explanation' not in q for q in payload['questions'])
        assert exams('ru')['usmle-step1']['question_count'] == exams('en')['usmle-step1']['question_count']
    finally:
        db.get(Exam, EXAM_ID).active = False
        db.execute(update(Question).where(Question.id.in_(all_ids)).values(status='draft'))
        db.commit()
