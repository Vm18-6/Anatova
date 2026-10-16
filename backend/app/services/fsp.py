"""German conversation stations: public view (no scores), answering, scoring.

The stations are static data (app/seed/fsp.py). A station is addressed by its string id; an attempt remembers the chosen option of each step.

The option ids the learner sees are opaque tokens that differ per attempt and per step (`option_token`), and the options are shuffled the same way: neither
the id nor the position says which sentence is the best one, and a learner cannot read the answer off the network traffic. Scores and reasons are never sent
before the learner has chosen.
"""

from __future__ import annotations

import hashlib
import random

from app.db.models import FspAttempt
from app.seed.fsp import REVIEW, STATIONS

BY_ID = {s["id"]: s for s in STATIONS}
RATINGS = ((0.85, "strong"), (0.65, "good"), (0.0, "needs_practice"))


def station(station_id: str) -> dict | None:
    return BY_ID.get(station_id)


def option_token(attempt_id: str, step_index: int, option_index: int) -> str:
    return hashlib.sha256(f"{attempt_id}:{step_index}:{option_index}".encode()).hexdigest()[:8]


def _index(step: dict, attempt_id: str, step_index: int, token: str) -> int | None:
    for i in range(len(step["options"])):
        if option_token(attempt_id, step_index, i) == token:
            return i
    return None


def _best_index(step: dict) -> int:
    return max(range(len(step["options"])), key=lambda i: step["options"][i]["score"])


def listing(best: dict[str, float], unlocked: bool) -> list[dict]:
    return [
        {"id": s["id"], "kind": s["kind"], "title": s["title"], "minutes": s["minutes"], "steps": len(s["steps"]), "free": bool(s["free"]), "locked": not (s["free"] or unlocked),
         "best_score": best.get(s["id"]), "review": REVIEW}
        for s in STATIONS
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
    return {"id": st["id"], "kind": st["kind"], "title": st["title"], "intro": st["intro"], "minutes": st["minutes"], "steps": steps, "glossary": st["glossary"], "review": REVIEW}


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
            "answered": len(attempt.answers), "steps": len(st["steps"]), "review_note": REVIEW}
