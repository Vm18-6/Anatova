"""openFDA drug-label connector (US structured product labels via DailyMed). Real label text only; nothing generated."""

from __future__ import annotations

import logging
import re

import httpx

from app.ai import cache
from app.core.config import settings

logger = logging.getLogger("anatova.openfda")
BASE = "https://api.fda.gov/drug/label.json"
_TRANSPORT: httpx.BaseTransport | None = None

SECTION_MAP = {
    "indications": "indications_and_usage",
    "contraindications": "contraindications",
    "adverse_effects": "adverse_reactions",
    "interactions": "drug_interactions",
    "dosing": "dosage_and_administration",
    "mechanism": "mechanism_of_action",
    "warnings": "warnings_and_cautions",
    "boxed_warning": "boxed_warning",
    "pregnancy": "pregnancy",
    "pediatric": "pediatric_use",
    "geriatric": "geriatric_use",
    "renal": "use_in_specific_populations",
}


def set_transport(t: httpx.BaseTransport | None) -> None:
    global _TRANSPORT
    _TRANSPORT = t


def _clip(items: list[str] | None, n: int = 3500) -> str:
    text = " ".join(items or [])
    text = re.sub(r"\s+", " ", text).strip()
    return text[:n] + ("…" if len(text) > n else "")


def lookup_label(name: str) -> dict | None:
    name = re.sub(r"[^\w\s\-]", "", name).strip()
    if len(name) < 3:
        return None
    hit = cache.cache_get("openfda", name.lower())
    if hit is not None:
        return hit or None
    query = f'(openfda.generic_name:"{name}" OR openfda.brand_name:"{name}" OR openfda.substance_name:"{name}")'
    params = {"search": query, "limit": 1}
    if getattr(settings, "OPENFDA_API_KEY", ""):
        params["api_key"] = settings.OPENFDA_API_KEY
    with httpx.Client(timeout=settings.SEARCH_TIMEOUT_SECONDS, transport=_TRANSPORT, headers={"User-Agent": "ANATOVA/2.0"}) as c:
        r = c.get(BASE, params=params)
    if r.status_code == 404:
        cache.cache_set("openfda", name.lower(), value={}, ttl=3600)
        return None
    r.raise_for_status()
    results = r.json().get("results") or []
    if not results:
        return None
    rec = results[0]
    of = rec.get("openfda", {})
    eff = str(rec.get("effective_time", ""))
    date = f"{eff[:4]}-{eff[4:6]}-{eff[6:8]}" if len(eff) == 8 else ""
    out = {
        "generic_name": (of.get("generic_name") or [name])[0].lower(),
        "brand_names": of.get("brand_name", [])[:6],
        "drug_class": ", ".join((of.get("pharm_class_epc") or [])[:3]),
        "moa_class": ", ".join((of.get("pharm_class_moa") or [])[:3]),
        "set_id": rec.get("set_id", ""),
        "effective_date": date,
        "label_url": f"https://dailymed.nlm.nih.gov/dailymed/lookup.cfm?setid={rec.get('set_id', '')}",
        "sections": {k: _clip(rec.get(v)) for k, v in SECTION_MAP.items() if rec.get(v)},
        "manufacturer": ", ".join((of.get("manufacturer_name") or [])[:1]),
    }
    cache.cache_set("openfda", name.lower(), value=out, ttl=7 * 86400)
    return out
