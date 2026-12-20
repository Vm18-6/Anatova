"""First practice material for three previously unpopulated topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-p'
CORE = {
    'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}),
}
TOPICS = {('cardiology', 'valvular-heart-disease'): 'Valvular heart disease'}


def stage(connection) -> dict:
    # On an empty database 0017 may have run before the core subject existed.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack P', core_subjects=CORE, topic_names=TOPICS)
