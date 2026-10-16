"""German conversation stations: public view (no scores), answering, scoring.

The stations are static data (app/seed/fsp.py). A station is addressed by its string id; an attempt remembers the chosen option of each step. The options of a
step are shuffled per attempt (the authored order puts the best sentence first), and the scores and reasons are never sent before the learner has chosen.
"""

from __future__ import annotations

import random

from app.db.models import FspAttempt
from app.seed.fsp import REVIEW, STATIONS

BY_ID = {s["id"]: s for s in STATIONS}
RATINGS = ((0.85, "strong"), (0.65, "good"), (0.0, "needs_practice"))


def station(station_id: str) -> dict | None:
    return BY_ID.get(station_id)


def _option_ids(step: dict) -> list[str]:
    return [f"o{i + 1}" for i in range(len(step["options"]))]


def _option(step: dict, option_id: str) -> dict | None:
    ids = _option_ids(step)
    return step["options"][ids.index(option_id)] if option_id in ids else None


def _best(step: dict) -> tuple[str, dict]:
    best_id = max(_option_ids(step), key=lambda oid: _option(step, oid)["score"])
    return best_id, _option(step, best_id)


def listing(best: dict[str, float], unlocked: bool) -> list[dict]:
    return [
        {"id": s["id"], "kind": s["kind"], "title": s["title"], "minutes": s["minutes"], "steps": len(s["steps"]), "free": bool(s["free"]), "locked": not (s["free"] or unlocked),
         "best_score": best.get(s["id"]), "review": REVIEW}
        for s in STATIONS
    ]


def public_station(st: dict, attempt: FspAttempt) -> dict:
    """What the learner sees: the other person's lines, the prompts and the German options (shuffled), with glosses, but no score and no reason."""
    steps = []
    for i, step in enumerate(st["steps"]):
        opts = [{"id": oid, "de": o["de"], "gloss": o["gloss"]} for oid, o in zip(_option_ids(step), step["options"])]
        random.Random(f"{attempt.id}:{i}").shuffle(opts)
        steps.append({"index": i, "prompt": step["prompt"], "other": step["other"], "options": opts})
    return {"id": st["id"], "kind": st["kind"], "title": st["title"], "intro": st["intro"], "minutes": st["minutes"], "steps": steps, "glossary": st["glossary"], "review": REVIEW}


def answer(st: dict, attempt: FspAttempt, step_index: int, option_id: str) -> dict:
    """Record the choice for a step and return the feedback (the score of the choice, the best sentence and the reason). A step is answered once:
    asking again returns the feedback of the first choice."""
    if not 0 <= step_index < len(st["steps"]):
        raise ValueError("Unknown step")
    step = st["steps"][step_index]
    if _option(step, option_id) is None:
        raise ValueError("Unknown option")
    key = str(step_index)
    repeated = key in attempt.answers
    if not repeated:
        attempt.answers = {**attempt.answers, key: option_id}
    chosen_id = attempt.answers[key]
    opt = _option(step, chosen_id)
    best_id, best = _best(step)
    return {"step": step_index, "option": chosen_id, "score": opt["score"], "why": opt["why"], "best_option": best_id, "best_de": best["de"], "best_gloss": best["gloss"], "repeated": repeated}


def result(st: dict, attempt: FspAttempt) -> dict:
    total = 2 * len(st["steps"])
    got = 0
    review = []
    for i, step in enumerate(st["steps"]):
        oid = attempt.answers.get(str(i))
        opt = _option(step, oid) if oid else None
        got += opt["score"] if opt else 0
        _, best = _best(step)
        review.append({
            "step": i, "prompt": step["prompt"], "other": step["other"],
            "chosen": ({"de": opt["de"], "gloss": opt["gloss"], "score": opt["score"], "why": opt["why"]} if opt else None),
            "best": {"de": best["de"], "gloss": best["gloss"]},
        })
    frac = got / total if total else 0.0
    return {"score": round(frac, 3), "points": got, "total": total, "rating": next(r for t, r in RATINGS if frac >= t), "review": review, "glossary": st["glossary"],
            "answered": len(attempt.answers), "steps": len(st["steps"]), "review_note": REVIEW}
