"""Versioned first practice for 3 clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-x'
CORE = {'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}), 'hematology': ('Hematology', 'drop', 7, {'ar': 'أمراض الدم', 'ru': 'Гематология', 'de': 'Hämatologie'})}
TOPICS = {('cardiology', 'chronic-coronary-syndromes'): 'Chronic coronary syndromes', ('hematology', 'haematological-malignancy'): 'Haematological malignancy'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack X', core_subjects=CORE, topic_names=TOPICS)
