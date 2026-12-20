"""Versioned depth questions for four existing clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-ax'
CORE = {'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض الجهاز التنفسي', 'ru': 'Пульмонология', 'de': 'Pneumologie'}), 'neurology': ('Neurology', 'brain', 5, {'ar': 'الأعصاب', 'ru': 'Неврология', 'de': 'Neurologie'}), 'infectious-diseases': ('Infectious Diseases', 'microbe', 6, {'ar': 'الأمراض المعدية', 'ru': 'Инфекционные болезни', 'de': 'Infektiologie'})}
TOPICS = {('infectious-diseases', 'meningitis'): 'Meningitis', ('neurology', 'epilepsy'): 'Epilepsy', ('respiratory-medicine', 'pulmonary-embolism'): 'Pulmonary embolism'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AX', core_subjects=CORE, topic_names=TOPICS)
