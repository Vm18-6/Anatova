"""Authored OSCE station batches (JSON), published by migration."""
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import OSCEStation
from app.services.osce import validate_station_schema


def stage(connection, batch: str) -> int:
    items = json.loads((Path(__file__).parent / f'{batch}.json').read_text(encoding='utf-8'))
    added = 0
    with Session(bind=connection) as db:
        for s in items:
            issues = validate_station_schema(s)
            if issues:
                raise ValueError(f"{s['title']}: {issues}")
            if db.scalar(select(OSCEStation.id).where(OSCEStation.title == s['title'])):
                continue
            db.add(OSCEStation(**s, status='approved', origin='seed'))
            added += 1
        db.flush()
    return added
