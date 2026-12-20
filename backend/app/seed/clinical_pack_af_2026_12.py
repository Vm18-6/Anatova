"""Versioned first practice for 3 clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-af'
CORE = {'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض الجهاز التنفسي', 'ru': 'Пульмонология', 'de': 'Pneumologie'}), 'general-surgery': ('General Surgery', 'scalpel', 10, {'ar': 'الجراحة العامة', 'ru': 'Общая хирургия', 'de': 'Allgemeinchirurgie'})}
TOPICS = {('general-surgery', 'assessment-of-the-acute-abdomen'): 'Assessment of the acute abdomen', ('respiratory-medicine', 'chronic-respiratory-follow-up'): 'Chronic respiratory follow-up'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AF', core_subjects=CORE, topic_names=TOPICS)
