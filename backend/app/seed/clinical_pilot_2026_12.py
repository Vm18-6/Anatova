"""Insert only the first bilingual draft pack, without modifying existing rows."""
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import urlparse
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import MetaData, Table, select

PACK = json.loads((Path(__file__).parent / 'clinical_pilot_2026_12.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pilot-2026-12-a'
LANGS = ('en', 'ru')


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
            assert parsed.scheme == 'https' and parsed.hostname in {'apicr.minzdrav.gov.ru', 'cr.minzdrav.gov.ru', 'www.nice.org.uk'}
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
    taxonomy = {tuple(r[:2]): tuple(r[2:]) for r in connection.execute(
        select(subjects.c.slug, topics.c.slug, subjects.c.id, topics.c.id, subjects.c.name)
        .join(topics, topics.c.subject_id == subjects.c.id)
    )}
    have = {r.id for r in connection.execute(select(questions.c.id).where(
        questions.c.id.in_([stable_id(item['concept'], lang) for item in PACK for lang in LANGS])
    ))}
    missing = sorted({(q['subject'], q['topic']) for q in PACK if (q['subject'], q['topic']) not in taxonomy})
    if missing:
        raise ValueError(f'Pilot topic slugs no longer exist: {missing}')
    total = Counter()
    stamp = datetime.now(timezone.utc)
    for item in PACK:
        subject_id, topic_id, specialty = taxonomy[item['subject'], item['topic']]
        for lang in LANGS:
            key = stable_id(item['concept'], lang)
            if key in have:
                continue  # keep work a clinician has already edited or approved
            q = item[lang]
            duplicate = connection.execute(select(questions.c.id).where(
                questions.c.language == lang, questions.c.stem == q['stem'],
            ).limit(1)).scalar_one_or_none()
            if duplicate:
                total['existing_stem_conflicts'] += 1
                continue
            connection.execute(questions.insert().values(
                id=key, subject_id=subject_id, topic_id=topic_id, specialty=specialty,
                stem=q['stem'], explanation=q['explanation'],
                options=[{'key': k, 'text': v} for k, v in zip('ABCD', q['options'], strict=True)],
                correct_key=item['correct_key'], difficulty=item['difficulty'], source='ANATOVA bilingual clinical pilot',
                references=item['references'], language=lang, status='draft', origin='seed',
                validation={
                    'concept_id': item['concept'], 'editorial_batch': BATCH, 'competency': item['skill'],
                    'review_status': 'medical_review_required', 'llm_checked': False,
                    'suggested_exam': 'medical-school',
                }, created_at=stamp, updated_at=stamp,
            ))
            total[item['subject']] += 1
    return dict(total)
