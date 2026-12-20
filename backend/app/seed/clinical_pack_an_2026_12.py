"""Versioned first practice for 3 clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-an'
CORE = {'pharmacology': ('Pharmacology', 'pill', 8, {'ar': 'علم الأدوية', 'ru': 'Фармакология', 'de': 'Pharmakologie'}), 'emergency-medicine': ('Emergency Medicine', 'siren', 9, {'ar': 'طب الطوارئ', 'ru': 'Неотложная медицина', 'de': 'Notfallmedizin'})}
TOPICS = {('emergency-medicine', 'sepsis'): 'Sepsis', ('pharmacology', 'autonomic-pharmacology'): 'Autonomic pharmacology'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AN', core_subjects=CORE, topic_names=TOPICS)
