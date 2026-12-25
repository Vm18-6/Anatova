"""Publish bilingual question batches (app/seed/bank/*.json). Each question rests on a quoted line of a named medical recommendation.

Rows are inserted as approved, with `review_status: medical_review_required` kept in the metadata: they were checked against the sources,
not by a physician.
"""
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import MetaData, Table, select

BANK = Path(__file__).parent / 'bank'
LANGS = ('en', 'ru')


def load(batch: str) -> list[dict]:
    return json.loads((BANK / f'{batch}.json').read_text(encoding='utf-8'))


def stable_id(concept: str, lang: str) -> str:
    return str(uuid5(NAMESPACE_URL, f'https://anatova.onrender.com/bank/{concept}/{lang}'))


def problems(items: list[dict]) -> list[str]:
    bad, concepts, stems = [], set(), set()
    for q in items:
        c = q['concept']
        if c in concepts:
            bad.append(f'{c}: duplicate concept')
        concepts.add(c)
        if q['correct_key'] not in tuple('ABCD') or not 1 <= q['difficulty'] <= 5:
            bad.append(f'{c}: key or difficulty')
        if not q['references'] or not all(r.get('title') and r.get('url', '').startswith('https://') and r.get('evidence') for r in q['references']):
            bad.append(f'{c}: references')
        for lang in LANGS:
            v = q[lang]
            options = {x.strip().casefold() for x in v['options']}
            if len(v['options']) != 4 or len(options) != 4 or '' in options:
                bad.append(f'{c} {lang}: options')
            if len(v['stem']) < 30 or len(v['explanation']) < 40:
                bad.append(f'{c} {lang}: text too short')
            key = v['stem'].strip().casefold()
            if key in stems:
                bad.append(f'{c} {lang}: duplicate stem')
            stems.add(key)
    return bad


def stage(connection, batch: str) -> int:
    items = load(batch)
    found = problems(items)
    if found:
        raise ValueError('; '.join(found[:10]))
    md = MetaData()
    subjects = Table('subjects', md, autoload_with=connection)
    topics = Table('topics', md, autoload_with=connection)
    questions = Table('questions', md, autoload_with=connection)
    exams = Table('exams', md, autoload_with=connection)
    links = Table('question_exams', md, autoload_with=connection)
    taxonomy = {(r[0], r[1]): (r[2], r[3], r[4]) for r in connection.execute(
        select(subjects.c.slug, topics.c.slug, subjects.c.id, topics.c.id, subjects.c.name).join(topics, topics.c.subject_id == subjects.c.id))}
    exam = connection.execute(select(exams.c.id).where(exams.c.code == 'medical-school')).scalar_one_or_none()
    accreditation = connection.execute(select(exams.c.id).where(exams.c.code == 'russian-accreditation')).scalar_one_or_none()
    by_code = dict(connection.execute(select(exams.c.code, exams.c.id)).all())
    stamp = datetime.now(timezone.utc)
    added = 0
    for item in items:
        place = taxonomy.get((item['subject'], item['topic']))
        if not place:
            continue  # a fresh database that has not been seeded with this subject
        ids = [stable_id(item['concept'], lang) for lang in LANGS]
        if connection.execute(select(questions.c.id).where(questions.c.id.in_(ids) | questions.c.stem.in_([item[x]['stem'] for x in LANGS])).limit(1)).first():
            continue
        for lang, key in zip(LANGS, ids):
            v = item[lang]
            connection.execute(questions.insert().values(
                id=key, subject_id=place[0], topic_id=place[1], specialty=place[2], stem=v['stem'], explanation=v['explanation'],
                options=[{'key': k, 'text': t} for k, t in zip('ABCD', v['options'])], correct_key=item['correct_key'],
                difficulty=item['difficulty'], source='ANATOVA, from medical recommendations', references=item['references'],
                language=lang, status='approved', origin='seed', created_at=stamp, updated_at=stamp,
                validation={'concept_id': item['concept'], 'editorial_batch': batch, 'competency': item['skill'],
                            'review_status': 'medical_review_required', 'checked': 'quote verified against source', 'llm_checked': False},
            ))
            targets = [exam, accreditation if lang == 'ru' else None]
            if lang == 'en':
                targets += [by_code.get(code) for code in item.get('exams', [])]
            for target in targets:
                if target:
                    connection.execute(links.insert().values(question_id=key, exam_id=target))
            added += 1
    return added


def refresh_sources(connection, batch: str) -> int:
    """Rewrite the quoted evidence and explanation of an already published batch. Stems, options and keys stay."""
    questions = Table('questions', MetaData(), autoload_with=connection)
    changed = 0
    for item in load(batch):
        for lang in LANGS:
            changed += connection.execute(questions.update().where(questions.c.id == stable_id(item['concept'], lang)).values(
                references=item['references'], explanation=item[lang]['explanation'])).rowcount
    return changed
