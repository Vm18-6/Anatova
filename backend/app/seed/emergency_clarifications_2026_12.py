"""Narrow evidence-based clarifications to existing question-bank records."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from sqlalchemy import MetaData, Table, select

PATCHES = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BY_STEM = {row['after']['stem']: row for row in PATCHES}


def added_references(stem: str) -> list[dict]:
    return BY_STEM[stem]['references'] if stem in BY_STEM else []


def previous_stem(stem: str) -> str:
    return BY_STEM[stem]['before']['stem'] if stem in BY_STEM else stem


def authored_fields(version: dict) -> dict:
    return {**version, 'options': [dict(key=k, text=t) for k, t in zip('ABCDE', version['options'], strict=True)]}


def fingerprint(row: dict, key: str, difficulty: int) -> str:
    values = [row['options'], key, row['explanation'], difficulty]
    return hashlib.sha256(json.dumps(values, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]


def apply(connection) -> dict[str, int]:
    table = Table('questions', MetaData(), autoload_with=connection)
    updated = 0
    skipped = 0
    for patch in PATCHES:
        before, after = (authored_fields(patch[label]) for label in ('before', 'after'))
        rows = connection.execute(select(table).where(
            table.c.origin == 'seed', table.c.language == patch['language'],
            table.c.stem.in_((before['stem'], after['stem'])),
        )).mappings().all()
        for row in rows:
            actual = {k: row[k] for k in before}
            key, difficulty = row['correct_key'], row['difficulty']
            previous_hash = fingerprint(actual, key, difficulty)
            validation = row['validation'] or {}
            if (key != patch['correct_key'] or actual not in (before, after)
                    or validation.get('seed_hash') not in (None, previous_hash)):
                skipped += 1
                continue
            refs = row['references'] or []
            have_urls = {r.get('url') for r in refs if isinstance(r, dict)}
            refs = refs + [r for r in patch['references'] if r['url'] not in have_urls]
            if actual == after and refs == row['references']:
                continue
            connection.execute(table.update().where(table.c.id == row['id']).values(
                **after, references=refs, updated_at=datetime.now(timezone.utc),
                validation={**validation, 'seed_hash': fingerprint(after, key, difficulty)},
            ))
            updated += 1
    return {'updated': updated, 'skipped_edits': skipped}
