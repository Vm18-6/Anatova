"""First practice material for three previously unpopulated topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-v'
CORE = {
    'pharmacology': ('Pharmacology', 'pill', 8, {'ar': 'علم الأدوية', 'ru': 'Фармакология', 'de': 'Pharmakologie'}),
}
TOPICS = {('pharmacology', 'dose-adjustment-and-monitoring'): 'Dose adjustment and monitoring'}


def stage(connection) -> dict:
    # On an empty database 0017 may have run before the core subject existed.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack V', core_subjects=CORE, topic_names=TOPICS)
