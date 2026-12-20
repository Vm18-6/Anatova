"""Paired review decisions in chemical eye injury, vitamin B12 deficiency and falls."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack
from app.seed.clinical_pack_ag_2026_12 import CORE, TOPICS

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-bl'


def stage(connection) -> dict:
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BL',
                      core_subjects={'neurology': CORE['neurology']}, topic_names={('neurology', 'peripheral-neuropathy'): TOPICS[('neurology', 'peripheral-neuropathy')]})
