"""Stage an authored bilingual OSCE station without granting learner visibility."""
import json
from pathlib import Path

from sqlalchemy import insert, select

from app.db.models import OSCEStation
from app.services.osce import validate_station_schema

STATION_ID = '9f3d7848-4af0-43a6-a85f-63af61e70367'
STATION = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))


def stage(connection) -> int:
    issues = validate_station_schema(STATION)
    if issues:
        raise ValueError(f'Invalid postpartum first-response station: {issues}')
    table = OSCEStation.__table__
    if connection.scalar(select(table.c.id).where(table.c.id == STATION_ID)):
        return 0
    if connection.scalar(select(table.c.id).where(table.c.title == STATION['title'])):
        raise ValueError('Postpartum first-response station title is in use by a different station')
    connection.execute(insert(table).values(id=STATION_ID, **STATION, status='draft', origin='seed'))
    return 1
