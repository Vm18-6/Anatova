"""Stage reviewed bilingual material as paired drafts without modifying existing rows."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlparse
from uuid import NAMESPACE_URL, uuid4, uuid5

from sqlalchemy import MetaData, Table, select

PACK = json.loads((Path(__file__).parent / 'clinical_pack_b_2026_12.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-b'
LANGS = ('en', 'ru')
# A new database runs the migrations before the regular seed job.
CORE_SUBJECTS = {
    'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}),
    'gastroenterology': ('Gastroenterology', 'stomach', 3, {'ar': 'أمراض الجهاز الهضمي', 'ru': 'Гастроэнтерология', 'de': 'Gastroenterologie'}),
    'nephrology-electrolytes': ('Nephrology & Electrolytes', 'kidney', 4, {'ar': 'أمراض الكلى والكهارل', 'ru': 'Нефрология и электролиты', 'de': 'Nephrologie & Elektrolyte'}),
}
TOPIC_NAMES = {
    ('cardiology', 'hypertension'): 'Hypertension',
    ('gastroenterology', 'pancreatitis'): 'Pancreatitis',
    ('nephrology-electrolytes', 'chronic-kidney-disease'): 'Chronic kidney disease',
}


def stable_id(concept: str, lang: str) -> str:
    return str(uuid5(NAMESPACE_URL, f'https://anatova.onrender.com/editorial/{BATCH}/{concept}/{lang}'))


def validate_pack() -> None:
    concepts = set()
    stems = set()
    for item in PACK:
        assert item['concept'] not in concepts, item['concept']
        concepts.add(item['concept'])
        assert item['correct_key'] in 'ABCD' and len(item['correct_key']) == 1
        assert 1 <= item['difficulty'] <= 5
        assert {r['region'] for r in item['references']} >= {'RU', 'UK'}
        for reference in item['references']:
            parsed = urlparse(reference['url'])
            assert parsed.scheme == 'https' and parsed.hostname in {'apicr.minzdrav.gov.ru', 'cr.minzdrav.gov.ru', 'www.nice.org.uk', 'cks.nice.org.uk'}
            assert all(reference.get(k) for k in ('title', 'section', 'version', 'evidence'))
        for lang in LANGS:
            q = item[lang]
            assert len(q['stem']) >= 30 and len(q['explanation']) >= 40
            assert (lang, q['stem'].casefold()) not in stems
            stems.add((lang, q['stem'].casefold()))
            assert len(q['options']) == 4 and len({x.strip().casefold() for x in q['options']}) == 4 and all(x.strip() for x in q['options'])


def stage(connection) -> dict:
    validate_pack()
    md = MetaData()
    subjects = Table('subjects', md, autoload_with=connection)
    topics = Table('topics', md, autoload_with=connection)
    questions = Table('questions', md, autoload_with=connection)
    existing = {s['slug']: s for s in connection.execute(select(subjects)).mappings()}
    for slug, (name, icon, sort_order, labels) in CORE_SUBJECTS.items():
        if slug not in existing:
            data = dict(id=str(uuid4()), slug=slug, name=name, icon=icon, sort_order=sort_order,
                        description='', translations={lang: {'name': label} for lang, label in labels.items()})
            connection.execute(subjects.insert().values(**data))
            existing[slug] = data
    current_topics = set(connection.execute(select(topics.c.subject_id, topics.c.slug)).tuples())
    for (subject_slug, topic_slug), name in TOPIC_NAMES.items():
        subject = existing[subject_slug]
        if (subject['id'], topic_slug) not in current_topics:
            connection.execute(topics.insert().values(id=str(uuid4()), subject_id=subject['id'], slug=topic_slug,
                                                       name=name, specialty=subject['name'], description=''))
    taxonomy = {tuple(r[:2]): tuple(r[2:]) for r in connection.execute(
        select(subjects.c.slug, topics.c.slug, subjects.c.id, topics.c.id, subjects.c.name)
        .join(topics, topics.c.subject_id == subjects.c.id)
    )}
    have = {r.id for r in connection.execute(select(questions.c.id).where(
        questions.c.id.in_([stable_id(item['concept'], lang) for item in PACK for lang in LANGS])
    ))}
    missing = sorted({(q['subject'], q['topic']) for q in PACK if (q['subject'], q['topic']) not in taxonomy})
    if missing:
        raise ValueError(f'Pack B topic slugs no longer exist: {missing}')
    total = Counter()
    stamp = datetime.now(timezone.utc)
    for item in PACK:
        subject_id, topic_id, specialty = taxonomy[item['subject'], item['topic']]
        pending = [lang for lang in LANGS if stable_id(item['concept'], lang) not in have]
        if any(connection.execute(select(questions.c.id).where(
            questions.c.language == lang, questions.c.stem == item[lang]['stem'],
        ).limit(1)).scalar_one_or_none() is not None for lang in pending):
            total['existing_stem_conflicts'] += 1
            continue  # Do not create a half pair when an existing stem collides.
        for lang in pending:
            key = stable_id(item['concept'], lang)
            q = item[lang]
            connection.execute(questions.insert().values(
                id=key, subject_id=subject_id, topic_id=topic_id, specialty=specialty,
                stem=q['stem'], explanation=q['explanation'],
                options=[{'key': k, 'text': v} for k, v in zip('ABCD', q['options'], strict=True)],
                correct_key=item['correct_key'], difficulty=item['difficulty'], source='ANATOVA bilingual clinical pack B',
                references=item['references'], language=lang, status='draft', origin='seed',
                validation={
                    'concept_id': item['concept'], 'editorial_batch': BATCH, 'competency': item['skill'],
                    'review_status': 'medical_review_required', 'llm_checked': False,
                    'suggested_exam': 'medical-school',
                }, created_at=stamp, updated_at=stamp,
            ))
            total[item['subject']] += 1
    return dict(total)
