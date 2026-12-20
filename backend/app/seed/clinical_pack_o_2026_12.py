"""First practice material for three previously unpopulated topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-o'
CORE = {
    'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض الجهاز التنفسي', 'ru': 'Пульмонология', 'de': 'Pneumologie'}),
    'gastroenterology': ('Gastroenterology', 'stomach', 3, {'ar': 'أمراض الجهاز الهضمي', 'ru': 'Гастроэнтерология', 'de': 'Gastroenterologie'}),
}
TOPICS = {('respiratory-medicine', 'interstitial-lung-disease'): 'Interstitial lung disease', ('gastroenterology', 'inflammatory-bowel-disease'): 'Inflammatory bowel disease'}


def stage(connection) -> dict:
    # On an empty database 0017 may have run before the core subject existed.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack O', core_subjects=CORE, topic_names=TOPICS)
