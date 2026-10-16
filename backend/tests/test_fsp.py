"""German conversation stations: content integrity, no leaked scores, scoring, plans."""

from __future__ import annotations

from sqlalchemy import select

from app.db.models import FspAttempt
from app.seed.fsp import STATIONS
from tests.conftest import make_user


def start(client, headers, sid):
    return client.post(f"/api/fsp/stations/{sid}/start", headers=headers)


def best_option(st, step_index):
    step = st["steps"][step_index]
    best = max(range(len(step["options"])), key=lambda i: step["options"][i]["score"])
    return f"o{best + 1}"


def test_every_station_is_complete_and_has_exactly_one_best_sentence():
    assert len(STATIONS) >= 3 and len({s["id"] for s in STATIONS}) == len(STATIONS)
    assert sum(1 for s in STATIONS if s["free"]) == 1  # one free preview
    for s in STATIONS:
        for lang in ("de", "en", "ar"):
            assert s["title"][lang] and s["intro"][lang], s["id"]
        assert len(s["steps"]) >= 6 and len(s["glossary"]) >= 10
        for g in s["glossary"]:
            assert g["de"] and g["ar"] and g["en"]
        for i, step in enumerate(s["steps"]):
            where = f"{s['id']} step {i}"
            for lang in ("de", "en", "ar"):
                assert step["other"][lang] and step["prompt"].get(lang if lang != "de" else "de"), where
            scores = [o["score"] for o in step["options"]]
            assert scores.count(2) == 1 and 3 <= len(scores) <= 4 and set(scores) <= {0, 1, 2} and 0 in scores, where
            for o in step["options"]:
                assert o["de"] and o["gloss"]["en"] and o["gloss"]["ar"], where
                if o["score"] < 2:
                    assert o["why"]["en"] and o["why"]["ar"], f"{where}: a weaker sentence needs its reason in English and Arabic"
            assert len({o["de"] for o in step["options"]}) == len(step["options"]), where


def test_the_listing_marks_the_paid_stations_as_locked_for_a_free_learner(client, student, premium):
    free = {s["id"]: s for s in client.get("/api/fsp/stations", headers=student["headers"]).json()["items"]}
    assert free["anamnese-brustschmerz"]["locked"] is False and free["anamnese-bauchschmerz"]["locked"] is True
    assert all(not s["locked"] for s in client.get("/api/fsp/stations", headers=premium["headers"]).json()["items"])


def test_the_first_station_is_a_free_preview_and_the_others_need_the_plan(client, student, pro, premium):
    assert start(client, student["headers"], "anamnese-brustschmerz").status_code == 201
    r = start(client, student["headers"], "anamnese-bauchschmerz")
    assert r.status_code == 403 and r.json()["detail"]["required_plan"] == "PREMIUM"
    assert start(client, pro["headers"], "arzt-arzt-pneumonie").status_code == 403
    assert start(client, premium["headers"], "arzt-arzt-pneumonie").status_code == 201
    assert start(client, premium["headers"], "no-such-station").status_code == 404


def test_the_station_sent_to_the_learner_has_no_scores_and_no_reasons(client, student):
    body = start(client, student["headers"], "anamnese-brustschmerz").json()
    text = str(body)
    assert "score" not in text and "why" not in text
    step = body["station"]["steps"][0]
    assert all(set(o) == {"id", "de", "gloss"} for o in step["options"])
    # shuffled: the authored order puts the best sentence first, a learner must not be able to rely on that
    firsts = {start(client, student["headers"], "anamnese-brustschmerz").json()["station"]["steps"][0]["options"][0]["id"] for _ in range(8)}
    assert len(firsts) > 1


def test_practice_mode_gives_the_reason_at_once_and_a_perfect_run_scores_full(client, student, db):
    h = student["headers"]
    st = next(s for s in STATIONS if s["id"] == "anamnese-brustschmerz")
    aid = start(client, h, st["id"]).json()["attempt_id"]
    poor = next(f"o{i + 1}" for i, o in enumerate(st["steps"][0]["options"]) if o["score"] == 0)
    fb = client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": poor}).json()
    assert fb["score"] == 0 and fb["why"]["en"] and fb["why"]["ar"] and fb["best_de"].startswith("Guten Tag")
    again = client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": best_option(st, 0)}).json()
    assert again["repeated"] is True and again["score"] == 0  # a step is answered once
    for i in range(1, len(st["steps"])):
        client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": i, "option": best_option(st, i)})
    res = client.post(f"/api/fsp/attempts/{aid}/finish", headers=h).json()["results"]
    assert res["points"] == 2 * (len(st["steps"]) - 1) and res["answered"] == len(st["steps"]) and res["rating"] == "strong" and len(res["review"]) == len(st["steps"])
    assert res["review"][0]["chosen"]["score"] == 0 and res["review"][0]["best"]["de"]
    row = db.scalar(select(FspAttempt).where(FspAttempt.id == aid))
    assert row.status == "completed" and row.score == res["score"]
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 1, "option": "o1"}).status_code == 409


def test_without_practice_mode_the_answer_reveals_nothing(client, student):
    h = student["headers"]
    aid = start(client, h, "anamnese-brustschmerz").json()["attempt_id"]
    out = client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": "o1", "coach": False}).json()
    assert out == {"step": 0, "recorded": True}


def test_unanswered_steps_count_zero_and_bad_input_is_refused(client, student):
    h = student["headers"]
    aid = start(client, h, "anamnese-brustschmerz").json()["attempt_id"]
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 99, "option": "o1"}).status_code == 422
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": "o9"}).status_code == 422
    res = client.post(f"/api/fsp/attempts/{aid}/finish", headers=h).json()["results"]
    assert res["points"] == 0 and res["rating"] == "needs_practice" and res["review"][0]["chosen"] is None


def test_an_attempt_belongs_to_its_learner(client, student):
    aid = start(client, student["headers"], "anamnese-brustschmerz").json()["attempt_id"]
    other = make_user(client, "FREE")
    assert client.get(f"/api/fsp/attempts/{aid}", headers=other["headers"]).status_code == 404
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=other["headers"], json={"step": 0, "option": "o1"}).status_code == 404


def test_the_content_is_never_sent_through_the_translation_layer(client, student):
    """German must stay German for an Arabic-speaking learner: the route is a plain one."""
    body = client.post("/api/fsp/stations/anamnese-brustschmerz/start", headers={**student["headers"], "X-Content-Language": "ar"}).json()
    assert "Guten Tag" in str(body["station"]["steps"][0]["options"])
