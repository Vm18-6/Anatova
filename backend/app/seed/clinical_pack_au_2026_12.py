"""Versioned depth questions for three curriculum topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-au'
CORE = {'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض الجهاز التنفسي', 'ru': 'Пульмонология', 'de': 'Pneumologie'}), 'neurology': ('Neurology', 'brain', 5, {'ar': 'الأعصاب', 'ru': 'Неврология', 'de': 'Neurologie'}), 'emergency-medicine': ('Emergency Medicine', 'siren', 9, {'ar': 'طب الطوارئ', 'ru': 'Неотложная медицина', 'de': 'Notfallmedizin'})}
TOPICS = {('emergency-medicine', 'sepsis'): 'Sepsis', ('neurology', 'stroke'): 'Stroke', ('respiratory-medicine', 'asthma-and-copd'): 'Asthma and COPD'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AU', core_subjects=CORE, topic_names=TOPICS)
