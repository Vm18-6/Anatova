"""Versioned first practice for 3 clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-ad'
CORE = {'respiratory-medicine': ('Respiratory Medicine', 'lungs', 1, {'ar': 'أمراض الجهاز التنفسي', 'ru': 'Пульмонология', 'de': 'Pneumologie'}), 'endocrinology': ('Endocrinology', 'flask', 2, {'ar': 'الغدد الصماء', 'ru': 'Эндокринология', 'de': 'Endokrinologie'}), 'emergency-medicine': ('Emergency Medicine', 'siren', 9, {'ar': 'طب الطوارئ', 'ru': 'Неотложная медицина', 'de': 'Notfallmedizin'})}
TOPICS = {('emergency-medicine', 'acute-chest-pain-and-dyspnoea'): 'Acute chest pain and dyspnoea', ('endocrinology', 'long-term-diabetes-care'): 'Long-term diabetes care', ('respiratory-medicine', 'pleural-disease'): 'Pleural disease'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AD', core_subjects=CORE, topic_names=TOPICS)
