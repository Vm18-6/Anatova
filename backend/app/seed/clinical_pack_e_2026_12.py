"""Versioned endocrine and obstetric draft questions."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-e'
CORE = {
    'endocrinology': ('Endocrinology', 'flask', 2, {'ar': 'الغدد الصماء', 'ru': 'Эндокринология', 'de': 'Endokrinologie'}),
}
TOPICS = {('endocrinology', 'adrenal-disease'): 'Adrenal disease'}


def stage(connection) -> dict:
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack E', core_subjects=CORE, topic_names=TOPICS)
