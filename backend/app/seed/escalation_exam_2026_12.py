"""A formative acute-care block, not a named licensing examination."""
from sqlalchemy import insert, select

from app.core.languages import ESCALATION_EXAM
from app.db.models import Exam, Question, QuestionExam
from app.seed.bilingual_pack import LANGS, stable_id

MEMBERS = (
    ('av', 'obstetrics-gynaecology-eclamptic-seizure-magnesium-sulfate'),
    ('aw', 'aki-recognise-oliguria-before-creatinine-rises'),
    ('ax', 'meningitis-antibiotic-before-indicated-neuroimaging'),
    ('ax', 'ectopic-unknown-location-do-not-start-methotrexate'),
    ('ax', 'epilepsy-status-after-two-benzodiazepines-escalate'),
    ('ax', 'pe-unstable-known-dvt-no-immediate-ctpa-echo'),
)
EXAM_ID = 'de393dc9-0885-440d-8ab6-c3c84bd32faf'


def stage(connection) -> int:
    q, e, link = Question.__table__, Exam.__table__, QuestionExam.__table__
    ids = {stable_id(f'clinical-pack-2026-12-{batch}', concept, lang) for batch, concept in MEMBERS for lang in LANGS}
    found = set(connection.scalars(select(q.c.id).where(q.c.id.in_(ids))))
    if found != ids:
        raise RuntimeError('Escalation exam prerequisites are missing; refusing to stage an incomplete question set')
    existing = connection.scalar(select(e.c.id).where(e.c.code == ESCALATION_EXAM))
    if existing and existing != EXAM_ID:
        raise RuntimeError('Escalation exam code is in use by a different block')
    if not existing:
        connection.execute(insert(e).values(id=EXAM_ID, code=ESCALATION_EXAM, name='Acute care: escalation and reassessment', category='Medical school',
            region='', description='Use case-based questions to practise reassessment and escalation in acute care. It is not a licensing exam.',
            config={'question_count': len(MEMBERS), 'minutes': 9, 'format': 'SBA'}, active=False, min_plan='PRO'))
    have = set(connection.scalars(select(link.c.question_id).where(link.c.exam_id == EXAM_ID)))
    missing = ids - have
    if missing:
        connection.execute(insert(link), [{'exam_id': EXAM_ID, 'question_id': i} for i in sorted(missing)])
    return len(missing)
