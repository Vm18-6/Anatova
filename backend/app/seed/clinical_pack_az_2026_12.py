"""Versioned depth questions for four existing clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-az'
CORE = {'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}), 'emergency-medicine': ('Emergency Medicine', 'siren', 9, {'ar': 'طب الطوارئ', 'ru': 'Неотложная медицина', 'de': 'Notfallmedizin'})}
TOPICS = {('cardiology', 'arrhythmias'): 'Arrhythmias', ('cardiology', 'syncope'): 'Syncope', ('emergency-medicine', 'trauma'): 'Trauma'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AZ', core_subjects=CORE, topic_names=TOPICS)
