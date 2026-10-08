"""Hand the study material to a physician or a native-speaking clinician for review, and take their corrections back.

    cd backend
    python -m app.seed.review_pack export  OUT_DIR           # writes the review files
    python -m app.seed.review_pack import  FILE.csv LANG     # applies the "Corrected translation" column of a returned sheet

`export` writes one readable Markdown file per kind of material (questions, drugs, clinical cases, OSCE stations; every statement with a
checkbox to tick) and one spreadsheet (UTF-8 CSV that Excel opens) per language with the English text, the shipped translation and an empty
"Corrected translation" column. Nothing here changes the platform: a reviewer's signature is theirs to give, outside this program.

`import` writes each non-empty correction into `app/seed/translations/<lang>.json` marked `"by": "curated"` (it overrides the machine
translation the next time the server starts) after the same checks every translation passes: the numbers, doses and dates must survive.
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

from app.seed import cases, drugs, osce, questions
from app.services import translate

LETTERS = "ABCDE"


def _md_questions() -> str:
    out = ["# Question bank for review", "", "Tick **Correct** when the keyed answer is the single best answer and the explanation is accurate and current; otherwise write what is wrong.", ""]
    for i, q in enumerate(questions.Q, 1):
        subject, topic, difficulty, stem, options, key, explanation = q[:7]
        out += [f"## Q{i}. {subject} / {topic} (difficulty {difficulty})", "", stem, ""]
        out += [f"* {'**' if j == key else ''}{LETTERS[j]}. {o}{'**  <- keyed' if j == key else ''}" for j, o in enumerate(options)]
        out += ["", f"Explanation: {explanation}", "", "- [ ] Correct   - [ ] Needs a change: ", ""]
    return "\n".join(out)


def _md_drugs() -> str:
    out = ["# Drug cards for review", "", "Check every line for accuracy and safety. A missing contraindication or interaction is as important as a wrong one.", ""]
    for i, d in enumerate(drugs.DRUGS, 1):
        out += [f"## D{i}. {d['generic_name']}", ""]
        for k, v in d.items():
            if k != "generic_name":
                out.append(f"* **{k.replace('_', ' ')}**: {v if not isinstance(v, (list, dict)) else json.dumps(v, ensure_ascii=False)}")
        out += ["", "- [ ] Correct   - [ ] Needs a change: ", ""]
    return "\n".join(out)


def _walk(value, depth: int = 0) -> list[str]:
    lines: list[str] = []
    pad = "  " * depth
    if isinstance(value, dict):
        for k, v in value.items():
            if isinstance(v, (dict, list)):
                lines.append(f"{pad}* **{k}**")
                lines += _walk(v, depth + 1)
            else:
                lines.append(f"{pad}* **{k}**: {v}")
    elif isinstance(value, list):
        for v in value:
            if isinstance(v, (dict, list)):
                lines += _walk(v, depth)
            else:
                lines.append(f"{pad}* {v}")
    else:
        lines.append(f"{pad}* {value}")
    return lines


def _md_cases() -> str:
    out = ["# Clinical cases for review", "", "Check the history, examination findings, investigations, the right answers and the teaching points of each stage.", ""]
    for i, c in enumerate(cases.CASES, 1):
        out += [f"## C{i}. {c['title']} ({c['specialty']}, difficulty {c['difficulty']})", ""] + _walk(c["data"]) + ["", "- [ ] Correct   - [ ] Needs a change: ", ""]
    return "\n".join(out)


def _md_osce() -> str:
    out = ["# OSCE stations for review", "", "Check the checklist items, which items are critical, the common mistakes and the model approach.", ""]
    for i, s in enumerate(osce.STATIONS, 1):
        out += [f"## S{i}. {s['title']} ({s['station_type']}, {s['specialty']})", ""]
        for k in ("candidate_instructions", "checklist", "common_mistakes", "model_approach"):
            out += [f"**{k.replace('_', ' ')}**", ""] + _walk(s[k]) + [""]
        out += ["- [ ] Correct   - [ ] Needs a change: ", ""]
    return "\n".join(out)


def export(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, text in (("questions.md", _md_questions()), ("drugs.md", _md_drugs()), ("cases.md", _md_cases()), ("osce.md", _md_osce())):
        p = out_dir / name
        p.write_text(text + "\n", encoding="utf-8")
        written.append(p)
    for lang in translate.TARGET_LANGS:
        entries = translate.read_bundle(lang)
        p = out_dir / f"translations_{lang}.csv"
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "English", "Shipped translation", "Made by", "Corrected translation", "Notes"])
            for key, e in sorted(entries.items(), key=lambda kv: kv[1]["en"].lower()):
                w.writerow([key[:12], e["en"], e["t"], e.get("by", "machine"), "", ""])
        written.append(p)
    return written


def import_corrections(path: Path, lang: str) -> tuple[int, list[str]]:
    if lang not in translate.TARGET_LANGS:
        raise SystemExit(f"language must be one of {', '.join(translate.TARGET_LANGS)}")
    entries = translate.read_bundle(lang)
    by_prefix = {k[:12]: k for k in entries}
    applied, rejected = 0, []
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            fixed = (row.get("Corrected translation") or "").strip()
            if not fixed:
                continue
            key = by_prefix.get((row.get("id") or "").strip())
            if not key:
                rejected.append(f"{row.get('id')}: unknown id")
                continue
            if not translate.valid_translation(entries[key]["en"], fixed, lang):
                rejected.append(f"{row.get('id')}: numbers, doses or dates differ from the English text, or the text is not in the language")
                continue
            entries[key]["t"], entries[key]["by"] = fixed, "curated"
            applied += 1
    if applied:
        translate.write_bundle(lang, entries)
    return applied, rejected


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[0] == "export":
        for p in export(Path(argv[1])):
            print(p)
        return 0
    if len(argv) >= 3 and argv[0] == "import":
        applied, rejected = import_corrections(Path(argv[1]), argv[2])
        print(f"{applied} corrections applied")
        for r in rejected:
            print("rejected:", r)
        return 1 if rejected else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
