"""Pre-translate the built-in study content into Russian, German and Arabic and write the reviewable bundle app/seed/translations/<lang>.json.

    cd backend
    AI_PROVIDER=gemini python -m app.seed.translate_content ru de ar        # gemini = the provider you want to translate with
    python -m app.seed.translate_content ru --role reasoning --workers 3

Resumable: strings already in the bundle are skipped. Every translation passes `valid_translation` (numbers intact, right script...) before it
is written. The bundle is plain JSON ({"<sha256 of the English>": {"en": "...", "t": "..."}}): hand it to a medical translator to correct.
The app loads it into the database at start-up (app/main.py), so production needs no AI call for this content.
"""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

from sqlalchemy import select

from app.api.drugs import drug_out
from app.db import session as dbsession
from app.db.models import ClinicalCase, Drug, Exam, OSCEStation, Question
from app.services import lessons, translate


def collect(db) -> list[str]:  # noqa: ANN001
    """Every translatable string of the built-in content, exactly as the API will later look it up."""
    seen: dict[str, None] = {}

    def add(payload) -> None:  # noqa: ANN001
        for s in translate.strings_in(payload):
            seen.setdefault(s, None)

    for d in db.scalars(select(Drug)):
        add(drug_out(d))
    for c in db.scalars(select(ClinicalCase)):
        add({"title": c.title, **(c.data or {})})
    for o in db.scalars(select(OSCEStation)):
        add({"title": o.title, "candidate_instructions": o.candidate_instructions, "checklist": o.checklist, "common_mistakes": o.common_mistakes, "model_approach": o.model_approach})
        ps = o.patient_state or {}
        add({"opening": ps.get("opening", ""), "default_reply": ps.get("default_reply", ""), "facts": [{"reveal": f.get("reveal", "")} for f in ps.get("facts", [])]})  # authored lines the choice menu shows as they are
        menu = ps.get("menu") or {}
        add({
            "groups": [{"title": g["title"], "options": [{"text": x["text"], "reply": x.get("reply", ""), "why": x.get("why", "")} for x in g["options"]]} for g in menu.get("groups", [])],
            "conclusion": [{"label": c["label"], "options": [{"text": x["text"], "why": x.get("why", "")} for x in c["options"]]} for c in menu.get("conclusion", [])],
        })
    for q in db.scalars(select(Question)):
        add({"stem": q.stem, "options": q.options, "explanation": q.explanation})
    for lesson in lessons.load_all().values():
        add(lessons.public_view(lesson))
        for st in lesson["steps"]:
            for q in st.get("checks", []):
                add({"explanation": q["explanation"]})
    for e in db.scalars(select(Exam)):
        add({"name": e.name, "description": e.description})
    return list(seen)


def run(langs: list[str], role: str, workers: int, limit: int | None) -> int:
    with dbsession.SessionLocal() as db:
        strings = collect(db)
    print(f"{len(strings)} translatable strings in the built-in content")
    failed_total = 0
    for lang in langs:
        entries = translate.read_bundle(lang)
        todo = [s for s in strings if translate.text_hash(s) not in entries]
        if limit:
            todo = todo[:limit]
        print(f"[{lang}] {len(entries)} already translated, {len(todo)} to do")
        chunks = translate._chunks(todo)  # noqa: SLF001
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(translate.translate_texts, chunk, lang, role): chunk for chunk in chunks}
            for fut in as_completed(futures):
                chunk = futures[fut]
                got = fut.result()
                for en, tr in got.items():
                    entries[translate.text_hash(en)] = {"en": en, "t": tr}
                done += len(got)
                translate.write_bundle(lang, entries)  # after every chunk, so an interrupted run loses nothing
                print(f"[{lang}] +{len(got)}/{len(chunk)}  ({done}/{len(todo)})", flush=True)
        failed = len(todo) - done
        failed_total += failed
        print(f"[{lang}] finished: {len(entries)} translations in {translate.bundle_path(lang)}; {failed} strings could not be translated and stay English")
    with dbsession.SessionLocal() as db:
        print("loaded into the database:", translate.load_bundle(db))
    return failed_total


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("langs", nargs="*", default=list(translate.TARGET_LANGS), help="ru de ar (default: all)")
    ap.add_argument("--role", default="reasoning", choices=["fast", "research", "reasoning"])
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--limit", type=int, default=None, help="only the first N missing strings per language (for a trial)")
    a = ap.parse_args()
    bad = [x for x in a.langs if x not in translate.TARGET_LANGS]
    if bad:
        sys.exit(f"unknown language(s): {bad}")
    sys.exit(1 if run(a.langs, a.role, a.workers, a.limit) else 0)
