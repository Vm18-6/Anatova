"""Versioned depth questions in cardiology and obstetrics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-av'
CORE = {'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'})}
TOPICS = {('cardiology', 'arrhythmias'): 'Arrhythmias'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AV', core_subjects=CORE, topic_names=TOPICS)
