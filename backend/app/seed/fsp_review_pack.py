"""Write every German sentence of the conversation stations into one numbered file for a German-speaking physician or teacher to correct.

    cd backend
    python -m app.seed.fsp_review_pack                 # writes docs/review_packets/FSP_german_review.md and FSP_russian_review.md

Each line has a number, so a correction is "Line 0042 - replace ... with ... because ...". The reviewer checks the German (register "Sie", idiom, medical wording)
and whether the best sentence is really the best one and the weaker ones really weaker. After the corrections are applied in app/seed/fsp.py, set REVIEW's status
to "reviewed" and record who reviewed it.
"""

from __future__ import annotations

from pathlib import Path

from app.seed.fsp import STATIONS
from app.services.fsp import _view, target_lang

OUT_DIR = Path(__file__).resolve().parents[3] / "docs" / "review_packets"
NAMES = {"de": "German", "ru": "Russian"}


def build(code: str = "de") -> str:
    lines: list[str] = []

    def add(text: str) -> None:
        lines.append(text)

    add(f"# {NAMES[code]} conversation stations: review copy")
    add("")
    add(f"Check every {NAMES[code]} sentence (formal register, idiom, medical wording) and whether the best sentence (score 2) is really best and the weaker ones (1, 0) really weaker.")
    add("Return corrections as: `Line 0042 - replace ... with ... because ...`.")
    add("")
    for s in (x if code == "de" else _view(x, code) for x in STATIONS if target_lang(x) == code):
        add(f"## {s['id']}: {s['title']['de']}")
        add(f"Intro (DE): {s['intro']['de']}")
        for i, step in enumerate(s["steps"], 1):
            add(f"### Step {i}")
            add(f"Task (EN): {step['prompt']['en']}")
            add(f"Other person (DE): {step['other']['de']}")
            for o in step["options"]:
                add(f"- [{o['score']}] {o['de']}")
                if o["why"]["en"]:
                    add(f"    - why (EN): {o['why']['en']}")
        add("### Glossary")
        for g in s["glossary"]:
            add(f"- {g['de']} = {g['en']} / {g['ar']}")
        add("")
    return "\n".join(f"{n:04d}  {t}" for n, t in enumerate(lines, 1)) + "\n"


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for lang in NAMES:
        out = OUT_DIR / f"FSP_{NAMES[lang].lower()}_review.md"
        out.write_text(build(lang), encoding="utf-8")
        print(f"wrote {out}")
