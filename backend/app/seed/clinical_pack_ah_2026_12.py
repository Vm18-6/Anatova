"""Versioned first practice for 3 clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-ah'
CORE = {'infectious-diseases': ('Infectious Diseases', 'microbe', 6, {'ar': 'الأمراض المعدية', 'ru': 'Инфекционные болезни', 'de': 'Infektiologie'}), 'general-surgery': ('General Surgery', 'scalpel', 10, {'ar': 'الجراحة العامة', 'ru': 'Общая хирургия', 'de': 'Allgemeinchirurgie'})}
TOPICS = {('general-surgery', 'surgical-infection-and-wounds'): 'Surgical infection and wounds', ('infectious-diseases', 'antimicrobial-stewardship'): 'Antimicrobial stewardship'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AH', core_subjects=CORE, topic_names=TOPICS)
