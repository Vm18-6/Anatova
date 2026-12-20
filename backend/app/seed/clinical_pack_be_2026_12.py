"""Versioned depth questions for three existing clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-be'
CORE = {'neurology': ('Neurology', 'brain', 5, {'ar': 'الأعصاب', 'ru': 'Неврология', 'de': 'Neurologie'}), 'hematology': ('Hematology', 'drop', 7, {'ar': 'أمراض الدم', 'ru': 'Гематология', 'de': 'Hämatologie'})}
TOPICS = {('hematology', 'anaemia'): 'Anaemia', ('hematology', 'venous-thrombosis'): 'Venous thrombosis', ('neurology', 'headache'): 'Headache'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BE', core_subjects=CORE, topic_names=TOPICS)
