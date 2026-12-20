"""Interactive lessons whose every statement is tied to a verbatim sentence of an official source.

A lesson (app/seed/lessons/*.json) is a list of steps; each step cites claims (`cite`). A claim is our English statement plus the exact words of the
source it rests on (`quote`, in the source's own language) and, when the source gives one, the strength label of the recommendation (`class`).
Nothing is trusted on the author's word: `check_offline` (run by the test suite) proves the structure is sound and that every number in a
statement also occurs in its quote; `check_against_source` (run by `python -m app.seed.verify_lessons`) proves the quote really is in the
published document. A lesson that fails either does not ship.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

LESSON_DIR = Path(__file__).resolve().parents[1] / "seed" / "lessons"
IMAGE_HOST = "https://upload.wikimedia.org/"  # the only image host the page security policy allows; keep in sync with build_csp in app/main.py
_WEB = re.compile(r"^https?://[^\s<>\"']+$", re.I)
_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


def norm(text: str) -> str:
    """Whitespace-insensitive, formatting-insensitive form used to compare a quote with a source (the source marks drugs with '**')."""
    return re.sub(r"\s+", " ", text.replace("*", "").replace("\u00a0", " ")).strip()


def numbers(text: str) -> set[str]:
    return {n.replace(",", ".") for n in _NUMBER.findall(text)}


@lru_cache(maxsize=1)
def load_all() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in sorted(LESSON_DIR.glob("*.json")):
        if p.name.endswith(".i18n.json"):
            continue  # curated translations of a lesson, not a lesson
        lesson = json.loads(p.read_text(encoding="utf-8"))
        out[lesson["slug"]] = lesson
    return out


def published() -> dict[str, dict]:
    """The lessons learners can see. A lesson with `"published": false` stays in the repository (and keeps being checked by the tests) but is not served."""
    return {slug: l for slug, l in load_all().items() if l.get("published", True)}


def curated(slug: str) -> dict[str, list[str]]:
    """Hand-written translations of a lesson ({"ru": [...], ...}), aligned with strings_for(); {} when there are none."""
    p = LESSON_DIR / f"{slug.replace('-', '_')}.i18n.json"
    return {k: v for k, v in json.loads(p.read_text(encoding="utf-8")).items() if isinstance(v, list)} if p.exists() else {}


def strings_for(lesson: dict) -> list[str]:
    """Every English string a learner can see in the lesson, in a fixed order: the order of the curated translation files (seed/lessons/<slug>.i18n.json)."""
    from app.services import translate

    explanations = [q["explanation"] for st in lesson["steps"] for q in st.get("checks", [])]
    return list(dict.fromkeys(translate.strings_in(public_view(lesson)) + explanations))


def check_offline(lesson: dict) -> list[str]:
    """Problems that can be found without the source document. Empty list = sound."""
    bad: list[str] = []
    claims = lesson.get("claims", {})
    sources = lesson.get("sources", {})
    for sid, source in sources.items():
        if not source.get("title") or source.get("language") not in ("ru", "en") or not _WEB.match(source.get("url", "")):
            bad.append(f"source {sid}: title, language and http(s) URL are required")
    for cid, c in claims.items():
        if c.get("source_id") and c["source_id"] not in sources:
            bad.append(f"claim {cid}: unknown source {c['source_id']}")
        if not c.get("text") or not c.get("quote"):
            bad.append(f"claim {cid}: text and quote are both required")
            continue
        missing = numbers(c["text"]) - numbers(c["quote"])
        if missing:
            bad.append(f"claim {cid}: the numbers {sorted(missing)} are in the statement but not in the quoted source")
    used: set[str] = set()
    src_url = (lesson.get("source") or {}).get("url", "")
    if src_url and not _WEB.match(src_url):
        bad.append("source.url must be an http(s) address")
    for st in lesson.get("steps", []):
        fig = st.get("figure")
        if fig:
            if not fig.get("image_url", "").startswith(IMAGE_HOST):
                bad.append(f"step {st['id']}: images must come from {IMAGE_HOST}")
            for need in ("alt", "caption", "credit", "license", "license_url", "page_url"):
                if not fig.get(need):
                    bad.append(f"step {st['id']}: the figure needs {need} (an image is only used with its author, licence and page)")
            for link in ("license_url", "page_url"):
                if fig.get(link) and not _WEB.match(str(fig[link])):
                    bad.append(f"step {st['id']}: {link} must be an http(s) address")
        for cid in st.get("cite", []):
            used.add(cid)
            if cid not in claims:
                bad.append(f"step {st['id']}: unknown claim {cid}")
        for q in st.get("checks", []):
            keys = {o["key"] for o in q["options"]}
            if q["correct"] not in keys:
                bad.append(f"check {q['id']}: the correct key is not among the options")
            if q.get("claim") not in claims:
                bad.append(f"check {q['id']}: it must cite a claim")
            if not q.get("explanation"):
                bad.append(f"check {q['id']}: no explanation")
        alg = st.get("algorithm")
        if alg:
            nodes = alg["nodes"]
            if alg["start"] not in nodes:
                bad.append(f"step {st['id']}: algorithm start is not a node")
            for nid, n in nodes.items():
                for o in n.get("options", []):
                    if o["next"] not in nodes:
                        bad.append(f"algorithm node {nid}: unknown next {o['next']}")
                if "result" in n:
                    if n.get("claim") not in claims:
                        bad.append(f"algorithm result {nid}: it must cite a claim")
                    else:
                        used.add(n["claim"])
                elif not n.get("options"):
                    bad.append(f"algorithm node {nid}: neither a question nor a result")
    for cid in claims:
        if cid not in used:
            used_by_check = any(q.get("claim") == cid for st in lesson["steps"] for q in st.get("checks", []))
            if not used_by_check:
                bad.append(f"claim {cid} is not used anywhere")
    return bad


def check_against_source(lesson: dict, source_text: str, *, source_id: str | None = None) -> list[str]:
    """Every quote must occur in the published document, and its strength label (if given) must stand within 800 characters of it."""
    bad: list[str] = []
    doc = norm(source_text)
    for cid, c in lesson.get("claims", {}).items():
        if c.get("source_id") != source_id:
            continue
        q = norm(c["quote"])
        i = doc.find(q)
        if i < 0:
            bad.append(f"claim {cid}: the quote is NOT in the source document")
            continue
        label = c.get("class")
        if label and norm(label) not in doc[max(0, i - 800) : i + len(q) + 800]:
            bad.append(f"claim {cid}: the strength label '{label}' is not next to the quote")
    return bad


def public_view(lesson: dict) -> dict:
    """What the learner's browser gets: the correct answers of the checks stay on the server until the learner answers."""
    out = json.loads(json.dumps(lesson))
    for st in out["steps"]:
        for q in st.get("checks", []):
            q.pop("correct", None)
            q.pop("explanation", None)
    return out


# ---- the database copy: what learners see, and what an administrator edits ----

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,58}[a-z0-9]$")
MAX_BYTES = 400_000


def ensure_seeded(db) -> None:
    """Copy the shipped lessons into the table the first time (an administrator's edit, or deletion, is never overwritten by the shipped text)."""
    from sqlalchemy import select

    from app.db.models import Lesson
    from app.services import tombstones

    have = set(db.scalars(select(Lesson.slug))) | tombstones.deleted(db, "lessons")
    added = False
    for slug, data in load_all().items():
        if slug not in have:
            db.add(Lesson(slug=slug, data=data, published=bool(data.get("published", True)), origin="seed"))
            added = True
    if added:
        tombstones.commit_seed(db)


def catalog(db) -> dict[str, dict]:
    """The lessons learners can see, from the database."""
    from sqlalchemy import select

    from app.db.models import Lesson

    ensure_seeded(db)
    return {r.slug: r.data for r in db.scalars(select(Lesson).where(Lesson.published.is_(True)).order_by(Lesson.created_at, Lesson.slug))}


def published_topics(db) -> dict[tuple[str, str], str]:
    """Link the catalogue only to published, topic-mapped lessons."""
    return {(l["subject_slug"], l["topic_slug"]): slug for slug, l in catalog(db).items()
            if isinstance(l.get("subject_slug"), str) and isinstance(l.get("topic_slug"), str)}


def validate(slug: str, data: dict, *, publish: bool) -> list[str]:
    """Problems with a lesson an administrator typed. The structure is always checked; publishing also needs every claim to be backed by its quote (`check_offline`)."""
    bad: list[str] = []
    if not SLUG_RE.match(slug):
        return ["The lesson id must be 4-60 characters: lower-case letters, digits and dashes (for example heart-failure-basics)."]
    if len(json.dumps(data)) > MAX_BYTES:
        return ["The lesson is too large."]
    if data.get("slug") != slug:
        bad.append(f"slug must be '{slug}'")
    for k in ("title", "summary", "specialty"):
        if not isinstance(data.get(k), str) or not data[k].strip():
            bad.append(f"{k} is required")
    if not isinstance(data.get("minutes"), int) or not 1 <= data["minutes"] <= 240:
        bad.append("minutes must be a whole number between 1 and 240")
    if not isinstance(data.get("source"), dict) or not data["source"].get("title"):
        bad.append("source (the official document) with a title is required")
    if not isinstance(data.get("claims"), dict):
        bad.append("claims must be an object")
    steps = data.get("steps")
    if not isinstance(steps, list) or not steps:
        bad.append("steps must be a non-empty list")
    elif any(not isinstance(s, dict) or not s.get("id") for s in steps):
        bad.append("every step needs an id")
    if bad:
        return bad
    try:
        problems = check_offline(data)
    except (KeyError, TypeError, AttributeError) as e:
        return [f"the structure is not valid ({type(e).__name__}: {e})"]
    return problems if publish else []
