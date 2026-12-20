"""First practice material for three previously unpopulated topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-u'
CORE = {
    'neurology': ('Neurology', 'brain', 5, {'ar': 'الأعصاب', 'ru': 'Неврология', 'de': 'Neurologie'}),
    'nephrology-electrolytes': ('Nephrology & Electrolytes', 'kidney', 4, {'ar': 'أمراض الكلى والكهارل', 'ru': 'Нефрология и электролиты', 'de': 'Nephrologie & Elektrolyte'}),
}
TOPICS = {('neurology', 'demyelinating-disease'): 'Demyelinating disease', ('nephrology-electrolytes', 'renal-replacement-therapy'): 'Renal replacement therapy'}


def stage(connection) -> dict:
    # On an empty database 0017 may have run before the core subject existed.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack U', core_subjects=CORE, topic_names=TOPICS)
