"""Authored case batches (JSON), published by migration."""
import json
from pathlib import Path

from sqlalchemy.orm import Session
from sqlalchemy import select

from app.db.models import ClinicalCase, Subject
from app.services.cases import validate_case_schema


def stage(connection, batch: str) -> int:
    items = json.loads((Path(__file__).parent / f'{batch}.json').read_text(encoding='utf-8'))
    added = 0
    with Session(bind=connection) as db:
        subjects = dict(db.execute(select(Subject.slug, Subject.id)).all())
        for c in items:
            issues = validate_case_schema(c['data'])
            if issues:
                raise ValueError(f"{c['title']}: {issues}")
            if c['subject'] not in subjects or db.scalar(select(ClinicalCase.id).where(ClinicalCase.title == c['title'])):
                continue
            db.add(ClinicalCase(title=c['title'], specialty=c['specialty'], subject_id=subjects[c['subject']], difficulty=c['difficulty'],
                                status='approved', origin='seed', data=c['data']))
            added += 1
        db.flush()
    return added
