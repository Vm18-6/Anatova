"""A formative acute-care block, not a named licensing examination."""
from sqlalchemy import insert, select

from app.core.languages import ACUTE_CARE_EXAM
from app.db.models import Exam, Question, QuestionExam
from app.seed.bilingual_pack import LANGS, stable_id

MEMBERS = (
    ('an', 'emergency-medicine-high-risk-sepsis-timely-antibiotics'),
    ('ao', 'emergency-medicine-opioid-toxicity-immediate-ventilation-support'),
    ('aq', 'gastroenterology-perforated-peptic-ulcer-peritonitis-urgent-surgery'),
    ('at', 'emergency-medicine-anaphylaxis-persistent-after-first-im-dose'),
    ('at', 'neurology-early-anterior-lvo-activate-thrombectomy-without-waiting'),
    ('at', 'cardiology-stemi-rapidly-available-primary-pci'),
)
EXAM_ID = '2929fd2b-0cba-4910-83cb-11d455a33c25'


def stage(connection) -> int:
    q, e, link = Question.__table__, Exam.__table__, QuestionExam.__table__
    ids = {stable_id(f'clinical-pack-2026-12-{batch}', concept, lang) for batch, concept in MEMBERS for lang in LANGS}
    found = set(connection.scalars(select(q.c.id).where(q.c.id.in_(ids))))
    if found != ids:
        raise RuntimeError('Acute-care exam prerequisites are missing; refusing to stage an incomplete question set')
    existing = connection.scalar(select(e.c.id).where(e.c.code == ACUTE_CARE_EXAM))
    if existing and existing != EXAM_ID:
        raise RuntimeError('Acute-care exam code is in use by a different block')
    if not existing:
        connection.execute(insert(e).values(id=EXAM_ID, code=ACUTE_CARE_EXAM, name='Acute care: time-critical decisions', category='Medical school',
            region='', description='A short medical school practice block on urgent clinical decisions. It is not a licensing exam.',
            config={'question_count': len(MEMBERS), 'minutes': 9, 'format': 'SBA'}, active=False, min_plan='PRO'))
    have = set(connection.scalars(select(link.c.question_id).where(link.c.exam_id == EXAM_ID)))
    missing = ids - have
    if missing:
        connection.execute(insert(link), [{'exam_id': EXAM_ID, 'question_id': i} for i in sorted(missing)])
    return len(missing)
