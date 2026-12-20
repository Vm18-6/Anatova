"""Versioned respiratory and cardiology draft questions."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-d'
CORE = {
    'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}),
    'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض التنفس', 'ru': 'Пульмонология', 'de': 'Pneumologie'}),
}
TOPICS = {('cardiology', 'arrhythmias'): 'Arrhythmias', ('respiratory-medicine', 'asthma-and-copd'): 'Asthma and COPD'}


def stage(connection) -> dict:
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack D', core_subjects=CORE, topic_names=TOPICS)
