"""Versioned depth questions for three existing clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-bb'
CORE = {'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}), 'nephrology-electrolytes': ('Nephrology & Electrolytes', 'kidney', 4, {'ar': 'أمراض الكلى والكهارل', 'ru': 'Нефрология и электролиты', 'de': 'Nephrologie & Elektrolyte'})}
TOPICS = {('cardiology', 'hypertension'): 'Hypertension', ('nephrology-electrolytes', 'chronic-kidney-disease'): 'Chronic kidney disease'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BB', core_subjects=CORE, topic_names=TOPICS)
