"""Versioned surgery and haematology draft questions."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-c'
CORE = {
    'general-surgery': ('General Surgery', 'scalpel', 10, {'ar': 'الجراحة العامة', 'ru': 'Общая хирургия', 'de': 'Allgemeinchirurgie'}),
    'hematology': ('Hematology', 'drop', 7, {'ar': 'أمراض الدم', 'ru': 'Гематология', 'de': 'Hämatologie'}),
}
TOPICS = {('general-surgery', 'appendicitis'): 'Appendicitis', ('hematology', 'venous-thrombosis'): 'Venous thrombosis'}


def stage(connection) -> dict:
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack C', core_subjects=CORE, topic_names=TOPICS)
