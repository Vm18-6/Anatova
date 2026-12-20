"""Versioned paired questions on diabetes, IPF and placental abruption."""
import json
from pathlib import Path

from app.seed.bilingual_pack import stage_pack
from app.seed.clinical_pack_ad_2026_12 import CORE as CORE_AD
from app.seed.clinical_pack_o_2026_12 import CORE as CORE_O

PACK = json.loads(Path(__file__).with_suffix('.json').read_text(encoding='utf-8'))
BATCH = 'clinical-pack-2026-12-bi'


def stage(connection) -> dict:
    return stage_pack(connection, pack=PACK, batch=BATCH, label='ANATOVA bilingual clinical pack BI', core_subjects={
        "endocrinology": CORE_AD["endocrinology"], "respiratory-medicine": CORE_O["respiratory-medicine"]
    }, topic_names={
        ("endocrinology", "diabetes-mellitus"): "Diabetes mellitus",
        ("respiratory-medicine", "interstitial-lung-disease"): "Interstitial lung disease"
    })
