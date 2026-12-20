"""Versioned depth questions for two existing clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-ba'
CORE = {'endocrinology': ('Endocrinology', 'flask', 2, {'ar': 'الغدد الصماء', 'ru': 'Эндокринология', 'de': 'Endokrinologie'}), 'gastroenterology': ('Gastroenterology', 'stomach', 3, {'ar': 'أمراض الجهاز الهضمي', 'ru': 'Гастроэнтерология', 'de': 'Gastroenterologie'})}
TOPICS = {('endocrinology', 'thyroid-disease'): 'Thyroid disease', ('gastroenterology', 'pancreatitis'): 'Pancreatitis'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BA', core_subjects=CORE, topic_names=TOPICS)
