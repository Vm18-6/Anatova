"""Versioned first practice for 3 clinical topics."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-ar'
CORE = {'infectious-diseases': ('Infectious Diseases', 'microbe', 6, {'ar': 'الأمراض المعدية', 'ru': 'Инфекционные болезни', 'de': 'Infektiologie'})}
TOPICS = {('infectious-diseases', 'healthcare-associated-infections'): 'Healthcare-associated infections'}


def stage(connection) -> dict:
    # Ensure legacy core topics also exist on an otherwise empty deploy.
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack AR', core_subjects=CORE, topic_names=TOPICS)
