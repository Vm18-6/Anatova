"""Paired review decisions in psoriatic arthritis, parathyroid assessment and endometriosis."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack
from app.seed.clinical_pack_m_2026_12 import CORE, TOPICS

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-bk'


def stage(connection) -> dict:
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BK',
                      core_subjects=CORE, topic_names=TOPICS)
