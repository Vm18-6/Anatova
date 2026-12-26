"""Structured topic guides: definition, classification, causes, mechanism, diagnosis, how to write the diagnosis, treatment.

One JSON file per topic in app/seed/guides, written in English and Russian, with an Arabic version added topic by topic (AI-translated). Each guide names its sources and keeps verbatim excerpts
from them; `check` enforces the structure and that every number in the treatment section also occurs in one of those excerpts, so a
dose cannot ship without a quoted source line behind it. None of this replaces review by a physician, and the page says so.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

GUIDE_DIR = Path(__file__).resolve().parents[1] / "seed" / "guides"
SECTIONS = ("definition", "classification", "causes", "mechanism", "diagnosis", "writing", "treatment")
LANGS = ("en", "ru")
EXTRA_LANGS = ("ar",)  # optional per guide; English is shown where a guide has none
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def _numbers(text: str) -> set[str]:
    text = re.sub(r"(?<=\d)[ \u00a0](?=\d{3}\b)", "", text)
    return {n.replace(",", ".") for n in _NUMBER.findall(text)}


def check(guide: dict) -> list[str]:
    bad: list[str] = []
    sources = guide.get("sources", {})
    if not sources:
        bad.append("no sources")
    for sid, s in sources.items():
        if not s.get("title") or not str(s.get("url", "")).startswith("https://"):
            bad.append(f"source {sid}: title and https URL required")
    evidence = guide.get("evidence", [])
    for e in evidence:
        if e.get("source") not in sources or len(e.get("quote", "")) < 20:
            bad.append("evidence entry needs a known source and a quote")
    quoted: set[str] = set()
    for e in evidence:
        quoted |= _numbers(e.get("quote", ""))
    for lang in LANGS + tuple(x for x in EXTRA_LANGS if x in guide):
        body = guide.get(lang) or {}
        if not body.get("title"):
            bad.append(f"{lang}: title missing")
        for key in SECTIONS:
            if not body.get(key):
                bad.append(f"{lang}: section {key} is empty")
        for line in body.get("treatment", []):
            missing = _numbers(line) - quoted
            if missing:
                bad.append(f"{lang}: treatment numbers {sorted(missing)} are not in any quoted excerpt: {line[:80]}")
    return bad


@lru_cache(maxsize=1)
def load_all() -> dict[tuple[str, str], dict]:
    out: dict[tuple[str, str], dict] = {}
    for p in sorted(GUIDE_DIR.glob("*.json")):
        g = json.loads(p.read_text(encoding="utf-8"))
        out[(g["subject"], g["topic"])] = g
    return out


def view(subject: str, topic: str, lang: str) -> dict | None:
    g = load_all().get((subject, topic))
    if not g:
        return None
    lang = lang if lang in LANGS or (lang in EXTRA_LANGS and lang in g) else "en"
    return {"subject": subject, "topic": topic, "language": lang, **g[lang], "sources": g["sources"], "evidence": g["evidence"]}
