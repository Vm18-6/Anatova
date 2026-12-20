"""First practice material for three previously unpopulated topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-r'
CORE = {
    'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض التنفس', 'ru': 'Пульмонология', 'de': 'Pneumologie'}),
    'endocrinology': ('Endocrinology', 'flask', 2, {'ar': 'الغدد الصماء', 'ru': 'Эндокринология', 'de': 'Endokrinologie'}),
}
TOPICS = {('respiratory-medicine', 'respiratory-failure'): 'Respiratory failure', ('endocrinology', 'pituitary-disease'): 'Pituitary disease'}


def stage(connection) -> dict:
    # On an empty database 0017 may have run before the core subject existed.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack R', core_subjects=CORE, topic_names=TOPICS)
