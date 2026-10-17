"""German conversation stations: public view (no scores), answering, scoring.

The stations are static data (app/seed/fsp.py). A station is addressed by its string id; an attempt remembers the chosen option of each step.

The option ids the learner sees are opaque tokens that differ per attempt and per step (`option_token`), and the options are shuffled the same way: neither
the id nor the position says which sentence is the best one, and a learner cannot read the answer off the network traffic. Scores and reasons are never sent
before the learner has chosen.
"""

from __future__ import annotations

import hashlib
import random

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import FspAttempt, FspStation
from app.seed.fsp import REVIEW, STATIONS
from app.services import tombstones

RATINGS = ((0.85, "strong"), (0.65, "good"), (0.0, "needs_practice"))
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,58}[a-z0-9]$")
KINDS = ("anamnese", "arzt-arzt", "aufklaerung", "other")
LANGS = ("de", "en", "ar")
TARGET_LANGS = ("de", "ru")  # the language a station teaches; its texts are stored under that code ("de" or "ru"), shown to the web app under "de"


def target_lang(data: dict) -> str:
    return data.get("lang") if data.get("lang") in TARGET_LANGS else "de"


def _view(node, code: str):  # noqa: ANN001, ANN202
    """A station's texts under the key of its own language (`ru`) are handed to the rest of the code and to the web app under `de`: one code path for every language."""
    if isinstance(node, dict):
        return {("de" if k == code else k): _view(v, code) for k, v in node.items()}
    if isinstance(node, list):
        return [_view(v, code) for v in node]
    return node


# ------------------------------------------------------------------------------------------------------------------------------ storage


def ensure_seeded(db: Session) -> None:
    """Copy the shipped stations into the table when they are missing (never touches a row an administrator has edited or unpublished)."""
    have = set(db.scalars(select(FspStation.id))) | tombstones.deleted(db, "fsp")
    added = False
    for n, st in enumerate(STATIONS):
        if st["id"] not in have:
            data = {k: v for k, v in st.items() if k != "id"}
            db.add(FspStation(id=st["id"], data=data, published=True, review=dict(REVIEW, status="draft"), origin="seed", sort_order=n))
            added = True
    if added:
        tombstones.commit_seed(db)


def as_station(row: FspStation) -> dict:
    """The station as the rest of this module uses it: the script plus its id, publication state and review state."""
    code = target_lang(row.data)
    data = row.data if code == "de" else _view(row.data, code)
    return {**data, "lang": code, "id": row.id, "published": row.published, "review": row.review or dict(REVIEW, status="draft"), "origin": row.origin}


def get_station(db: Session, station_id: str, *, include_unpublished: bool = False) -> dict | None:
    ensure_seeded(db)
    row = db.get(FspStation, station_id)
    if not row or (not row.published and not include_unpublished):
        return None
    return as_station(row)


def all_stations(db: Session, *, include_unpublished: bool = False) -> list[dict]:
    ensure_seeded(db)
    rows = db.scalars(select(FspStation).order_by(FspStation.sort_order, FspStation.created_at))
    return [as_station(r) for r in rows if r.published or include_unpublished]


# ------------------------------------------------------------------------------------------------------------------------------ validation


def _loc(node, where: str, issues: list[str], need=LANGS) -> None:
    if not isinstance(node, dict) or any(not isinstance(node.get(k), str) or not node[k].strip() for k in need):
        issues.append(f"{where}: needs a text in {', '.join(need)}")


def validate_station(data) -> list[str]:  # noqa: ANN001
    """Problems that make a station unusable or unfair (an empty list = valid). The rules are the ones the shipped stations are tested against."""
    issues: list[str] = []
    if not isinstance(data, dict):
        return ["the station must be a JSON object"]
    if data.get("lang", "de") not in TARGET_LANGS:
        issues.append("lang must be de or ru")
    tk = target_lang(data)
    langs = (tk, "en", "ar")
    if data.get("kind") not in KINDS:
        issues.append(f"kind must be one of {', '.join(KINDS)}")
    if not isinstance(data.get("free"), bool):
        issues.append("free must be true or false")
    if not isinstance(data.get("minutes"), int) or not 1 <= data["minutes"] <= 60:
        issues.append("minutes must be a whole number from 1 to 60")
    _loc(data.get("title"), "title", issues, need=langs)
    _loc(data.get("intro"), "intro", issues, need=langs)
    steps = data.get("steps")
    if not isinstance(steps, list) or not 3 <= len(steps) <= 30:
        return issues + ["steps must be a list of 3 to 30 steps"]
    for i, step in enumerate(steps, 1):
        w = f"step {i}"
        if not isinstance(step, dict):
            issues.append(f"{w}: must be an object")
            continue
        _loc(step.get("prompt"), f"{w} prompt", issues, need=langs)
        _loc(step.get("other"), f"{w} other", issues, need=langs)
        if step.get("phase") is not None:
            _loc(step["phase"], f"{w} phase", issues, need=langs)
        opts = step.get("options")
        if not isinstance(opts, list) or not 3 <= len(opts) <= 4:
            issues.append(f"{w}: 3 or 4 options are needed")
            continue
        scores = [o.get("score") if isinstance(o, dict) else None for o in opts]
        if any(sc not in (0, 1, 2) for sc in scores) or scores.count(2) != 1 or 0 not in scores:
            issues.append(f"{w}: exactly one option with score 2, none other than 0, 1 or 2, and at least one with score 0")
        for k, o in enumerate(opts, 1):
            if not isinstance(o, dict) or not isinstance(o.get(tk), str) or not o[tk].strip():
                issues.append(f"{w} option {k}: the sentence in {tk} is missing")
                continue
            _loc(o.get("gloss"), f"{w} option {k} gloss", issues, need=("en", "ar"))
            if o.get("score") in (0, 1):
                _loc(o.get("why"), f"{w} option {k} why", issues, need=("en", "ar"))
        if all(isinstance(o, dict) and isinstance(o.get(tk), str) for o in opts) and len({o[tk].strip() for o in opts}) != len(opts):
            issues.append(f"{w}: two options are identical")
    gl = data.get("glossary")
    if not isinstance(gl, list) or not gl or any(not isinstance(g, dict) or not all(isinstance(g.get(k), str) and g[k].strip() for k in (tk, "ar", "en")) for g in gl):
        issues.append("glossary: a list of words, each with de, ar and en")
    return issues


def option_token(attempt_id: str, step_index: int, option_index: int) -> str:
    return hashlib.sha256(f"{attempt_id}:{step_index}:{option_index}".encode()).hexdigest()[:8]


def _index(step: dict, attempt_id: str, step_index: int, token: str) -> int | None:
    for i in range(len(step["options"])):
        if option_token(attempt_id, step_index, i) == token:
            return i
    return None


def _best_index(step: dict) -> int:
    return max(range(len(step["options"])), key=lambda i: step["options"][i]["score"])


def listing(db: Session, best: dict[str, float], unlocked: bool) -> list[dict]:
    return [
        {"id": s["id"], "kind": s["kind"], "title": s["title"], "minutes": s["minutes"], "steps": len(s["steps"]), "free": bool(s["free"]), "lang": s["lang"], "locked": not (s["free"] or unlocked),
         "best_score": best.get(s["id"]), "review": s["review"]}
        for s in all_stations(db)
    ]


def public_station(st: dict, attempt: FspAttempt) -> dict:
    """What the learner sees: the other person's lines, the prompts and the German options (shuffled, opaque ids), with glosses, but no score and no reason."""
    steps = []
    for i, step in enumerate(st["steps"]):
        opts = [{"id": option_token(attempt.id, i, k), "de": o["de"], "gloss": o["gloss"]} for k, o in enumerate(step["options"])]
        random.Random(f"{attempt.id}:{i}").shuffle(opts)
        out = {"index": i, "prompt": step["prompt"], "other": step["other"], "options": opts}
        if step.get("phase"):
            out["phase"] = step["phase"]
        steps.append(out)
    return {"id": st["id"], "kind": st["kind"], "lang": st["lang"], "title": st["title"], "intro": st["intro"], "minutes": st["minutes"], "steps": steps, "glossary": st["glossary"], "review": st["review"]}


def answer(st: dict, attempt: FspAttempt, step_index: int, token: str) -> dict:
    """Record the choice for a step and return the feedback (the score of the choice, the best sentence and the reason). A step is answered once:
    asking again returns the feedback of the first choice."""
    if not 0 <= step_index < len(st["steps"]):
        raise ValueError("Unknown step")
    step = st["steps"][step_index]
    if _index(step, attempt.id, step_index, token) is None:
        raise ValueError("Unknown option")
    key = str(step_index)
    repeated = key in attempt.answers
    if not repeated:
        attempt.answers = {**attempt.answers, key: token}
    chosen = step["options"][_index(step, attempt.id, step_index, attempt.answers[key])]
    best_i = _best_index(step)
    best = step["options"][best_i]
    return {"step": step_index, "option": attempt.answers[key], "score": chosen["score"], "why": chosen["why"], "best_option": option_token(attempt.id, step_index, best_i),
            "best_de": best["de"], "best_gloss": best["gloss"], "repeated": repeated}


def result(st: dict, attempt: FspAttempt) -> dict:
    total = 2 * len(st["steps"])
    got = 0
    review = []
    for i, step in enumerate(st["steps"]):
        token = attempt.answers.get(str(i))
        k = _index(step, attempt.id, i, token) if token else None
        opt = step["options"][k] if k is not None else None
        got += opt["score"] if opt else 0
        best = step["options"][_best_index(step)]
        review.append({
            "step": i, "prompt": step["prompt"], "other": step["other"], "phase": step.get("phase"),
            "chosen": ({"de": opt["de"], "gloss": opt["gloss"], "score": opt["score"], "why": opt["why"]} if opt else None),
            "best": {"de": best["de"], "gloss": best["gloss"]},
        })
    frac = got / total if total else 0.0
    return {"score": round(frac, 3), "points": got, "total": total, "rating": next(r for t, r in RATINGS if frac >= t), "review": review, "glossary": st["glossary"],
            "answered": len(attempt.answers), "steps": len(st["steps"]), "review_note": st["review"]}
