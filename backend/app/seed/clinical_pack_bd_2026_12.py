"""Versioned depth questions for three existing clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-bd'
CORE = {'cardiology': ('Cardiology', 'heart', 0, {'ar': 'أمراض القلب', 'ru': 'Кардиология', 'de': 'Kardiologie'}), 'endocrinology': ('Endocrinology', 'flask', 2, {'ar': 'الغدد الصماء', 'ru': 'Эндокринология', 'de': 'Endokrinologie'}), 'general-surgery': ('General Surgery', 'scalpel', 10, {'ar': 'الجراحة العامة', 'ru': 'Общая хирургия', 'de': 'Allgemeinchirurgie'})}
TOPICS = {('cardiology', 'valvular-heart-disease'): 'Valvular heart disease', ('endocrinology', 'adrenal-disease'): 'Adrenal disease', ('general-surgery', 'appendicitis'): 'Appendicitis'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BD', core_subjects=CORE, topic_names=TOPICS)
