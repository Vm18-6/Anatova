"""Versioned corrections to the authored questions and anaphylaxis station.

Only the identified seed's unchanged fields are replaced. No identifiers,
answer keys, publication states, translations, tags or attempts are removed.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from sqlalchemy import MetaData, Table, select

CONTENT = json.loads((Path(__file__).parent / 'clinical_corrections_2026_12.json').read_text(encoding='utf-8'))
CORRECTIONS = CONTENT['mcq']
NEW_STEMS = {r['changes'].get('stem', [r['stem'], r['stem']])[1]: r for r in CORRECTIONS}


def reference_for(stem: str) -> list[dict]:
    patch = NEW_STEMS.get(stem)
    return [CONTENT['references'][patch['group']]] if patch else []


def seed_alias(stem: str) -> str:
    patch = NEW_STEMS.get(stem)
    return patch['stem'] if patch else stem


def _with_ref(refs, ref):
    return refs if any(isinstance(r, dict) and r.get('url') == ref['url'] for r in refs) else [*refs, ref]


def apply(connection) -> dict:
    md = MetaData()
    questions = Table('questions', md, autoload_with=connection)
    osce = Table('osce_stations', md, autoload_with=connection)
    cached = Table('content_translations', md, autoload_with=connection)
    cases = Table('clinical_cases', md, autoload_with=connection)
    counts = {'mcq': 0, 'osce': 0, 'cases': 0, 'ru': 0, 'edited_fields_not_overwritten': 0}
    for entry in CORRECTIONS:
        changes = entry['changes']
        stems = changes.get('stem', [entry['stem']])
        rows = connection.execute(select(questions).where(
            questions.c.origin == 'seed', questions.c.language == entry['language'], questions.c.stem.in_(stems),
            questions.c.correct_key == entry['correct_key'],
        )).mappings().all()
        for row in rows:
            data = {}
            coherent = True
            for field, (before, after) in changes.items():
                if field.startswith('option_'):
                    key = field.removeprefix('option_')
                    option = next((o for o in row['options'] if o.get('key') == key), None)
                    if option is None or option.get('text') not in (before, after):
                        coherent = False
                        break
                    if option['text'] == before:
                        data['options'] = [{**o, 'text': after} if o.get('key') == key else o for o in row['options']]
                else:
                    if row[field] not in (before, after):
                        coherent = False
                        break
                    if row[field] == before:
                        data[field] = after
            if not coherent:
                counts['edited_fields_not_overwritten'] += 1
                continue
            refs = row['references'] or []
            new_refs = _with_ref(refs, CONTENT['references'][entry['group']])
            if refs != new_refs:
                data['references'] = new_refs
            if data:
                # Keep future seed refreshes working without treating historical edits as untouched.
                baseline = [data.get('options', row['options']), row['correct_key'], data.get('explanation', row['explanation']), row['difficulty']]
                previous = [row['options'], row['correct_key'], row['explanation'], row['difficulty']]
                previous_hash = hashlib.sha256(json.dumps(previous, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                validation = row['validation'] or {}
                if validation.get('seed_hash') in (None, previous_hash):
                    new_hash = hashlib.sha256(json.dumps(baseline, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
                    data['validation'] = {**validation, 'seed_hash': new_hash}
                connection.execute(questions.update().where(questions.c.id == row['id']).values(**data))
                counts['mcq'] += 1

    entry = CONTENT['osce']
    rows = connection.execute(select(osce).where(osce.c.title == entry['title'], osce.c.origin == 'seed')).mappings().all()
    for row in rows:
        patch = {}
        check = list(row['checklist'] or [])
        if entry['before_check'] in check:
            patch['checklist'] = [entry['after_check'] if item == entry['before_check'] else item for item in check]
        if row['model_approach'] == entry['before_approach']:
            patch['model_approach'] = entry['after_approach']
        state = row['patient_state'] or {}
        menu = state.get('menu') or {}
        updated_groups = []
        for group in menu.get('groups', []):
            options = []
            for opt in group.get('options', []):
                fix = entry.get('menu', {}).get(opt.get('id'))
                if fix:
                    field, before, after = fix
                    if opt.get(field) == before:
                        opt = {**opt, field: after}
                options.append(opt)
            updated_groups.append({**group, 'options': options})
        if updated_groups != menu.get('groups', []):
            patch['patient_state'] = {**state, 'menu': {**menu, 'groups': updated_groups}}
        if patch:
            connection.execute(osce.update().where(osce.c.id == row['id']).values(**patch))
            counts['osce'] += 1

    entry = CONTENT['paediatric_case']
    case_rows = connection.execute(select(cases).where(cases.c.title == entry['title'], cases.c.origin == 'seed')).mappings().all()
    for row in case_rows:
        data = row['data'] or {}
        mg = data.get('management') or {}
        if mg.get('explanation') in (entry['before'], entry['after']):
            changed = {**mg, 'explanation': entry['after'], 'references': _with_ref(mg.get('references') or [], entry['reference'])}
            if changed != mg:
                connection.execute(cases.update().where(cases.c.id == row['id']).values(data={**data, 'management': changed}))
                counts['cases'] += 1

    for en, ru in CONTENT['ru'].items():
        text_hash = hashlib.sha256(en.strip().encode('utf-8')).hexdigest()
        if connection.execute(select(cached.c.id).where(cached.c.text_hash == text_hash, cached.c.lang == 'ru')).scalar_one_or_none() is None:
            connection.execute(cached.insert().values(
                id=str(uuid4()), text_hash=text_hash, lang='ru', text=ru, model='curated',
                created_at=datetime.now(timezone.utc),
            ))
            counts['ru'] += 1
    return counts
