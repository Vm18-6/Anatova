"""First practice material for three previously unpopulated subjects."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-f'


def stage(connection) -> dict:
    # The required subjects and topics are already present from 0017.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack F', core_subjects={}, topic_names={})
