"""First practice material for three previously unpopulated topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-q'
CORE = {
    'hematology': ('Hematology', 'drop', 7, {'ar': 'أمراض الدم', 'ru': 'Гематология', 'de': 'Hämatologie'}),
    'neurology': ('Neurology', 'brain', 5, {'ar': 'الأعصاب', 'ru': 'Неврология', 'de': 'Neurologie'}),
}
TOPICS = {('hematology', 'transfusion-medicine'): 'Transfusion medicine', ('neurology', 'movement-disorders'): 'Movement disorders'}


def stage(connection) -> dict:
    # On an empty database 0017 may have run before the core subject existed.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack Q', core_subjects=CORE, topic_names=TOPICS)
