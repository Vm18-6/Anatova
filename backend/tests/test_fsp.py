"""German conversation stations: content integrity, no leaked scores or answers, scoring, plans."""

from __future__ import annotations

import re
from statistics import mean

from sqlalchemy import select

from app.db.models import FspAttempt
from app.seed.fsp import STATIONS as RAW
from app.services.fsp import _view, option_token, target_lang
from tests.conftest import make_user


STATIONS = [s if target_lang(s) == "de" else _view(s, target_lang(s)) for s in RAW]  # the stations as the code and the web app see them (the language taught under "de")
GERMAN = [s for s in RAW if target_lang(s) == "de"]


def start(client, headers, sid):
    return client.post(f"/api/fsp/stations/{sid}/start", headers=headers)


def token_of(st, aid, step_index, score):
    """The opaque id the learner was given for the (first) option with this score."""
    k = next(i for i, o in enumerate(st["steps"][step_index]["options"]) if o["score"] == score)
    return option_token(aid, step_index, k)


def test_every_station_is_complete_and_has_exactly_one_best_sentence():
    assert len(STATIONS) >= 4 and len({s["id"] for s in STATIONS}) == len(STATIONS)
    assert sum(1 for s in RAW if s["free"] and target_lang(s) == "de") == 1 and sum(1 for s in RAW if s["free"] and target_lang(s) == "ru") == 1  # one free preview per language
    for s in STATIONS:
        for lang in ("de", "en", "ar"):
            assert s["title"][lang] and s["intro"][lang], s["id"]
        assert len(s["steps"]) >= 7 and len(s["glossary"]) >= 10
        for g in s["glossary"]:
            assert g["de"] and g["ar"] and g["en"]
        for i, step in enumerate(s["steps"]):
            where = f"{s['id']} step {i}"
            for lang in ("de", "en", "ar"):
                assert step["other"][lang] and step["prompt"][lang], where
            scores = [o["score"] for o in step["options"]]
            assert scores.count(2) == 1 and 3 <= len(scores) <= 4 and set(scores) <= {0, 1, 2} and 0 in scores, where
            for o in step["options"]:
                assert o["de"] and o["gloss"]["en"] and o["gloss"]["ar"], where
                if o["score"] < 2:
                    assert o["why"]["en"] and o["why"]["ar"], f"{where}: a weaker sentence needs its reason in English and Arabic"
            assert len({o["de"] for o in step["options"]}) == len(step["options"]), where
            if step.get("phase"):
                assert all(step["phase"][lang] for lang in ("de", "en", "ar")), where


def test_the_best_sentence_cannot_be_found_by_its_length():
    """The weaker sentences are as long as the best one: a learner who always picks the longest sentence must not win."""
    longest_is_best, ratios, steps = 0, [], 0
    for s in STATIONS:
        for step in s["steps"]:
            opts = step["options"]
            best = next(o for o in opts if o["score"] == 2)
            others = [o for o in opts if o is not best]
            steps += 1
            longest_is_best += all(len(best["de"]) > len(o["de"]) for o in others)
            ratios.append(len(best["de"]) / mean(len(o["de"]) for o in others))
    assert longest_is_best / steps <= 0.4, f"the best sentence is the longest in {longest_is_best} of {steps} steps"
    assert mean(ratios) <= 1.2, f"the best sentence is on average {mean(ratios):.2f} times as long as the others"


def test_the_weaker_sentences_are_not_marked_by_a_pattern_in_their_form():
    """A few of the mistakes real candidates make must actually be in the options: informal 'du', jargon, a reproach, a diagnosis said aloud."""
    text = " ".join(o["de"] for s in GERMAN for step in s["steps"] for o in step["options"] if o["score"] == 0)
    assert re.search(r"\bdu\b|\bhast du\b|\bdich\b", text) and "Dyspnoe" in text and "Warum" in text
    best = " ".join(o["de"] for s in GERMAN for step in s["steps"] for o in step["options"] if o["score"] == 2)
    assert not re.search(r"\bdu\b|\bdich\b|\bdein", best)  # the best sentences are in the formal register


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


def test_the_station_sent_to_the_learner_has_no_scores_no_reasons_and_no_telltale_ids(client, student):
    body = start(client, student["headers"], "anamnese-brustschmerz").json()
    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield k
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    assert not {"score", "why", "best", "best_option"} & set(keys(body))  # no scores and no reasons before the learner has chosen
    ids = [o["id"] for step in body["station"]["steps"] for o in step["options"]]
    assert all(set(o) == {"id", "de", "gloss"} for step in body["station"]["steps"] for o in step["options"])
    assert not any(re.fullmatch(r"o\d", i) for i in ids) and len(set(ids)) == len(ids)  # opaque, not 'o1' for the best sentence
    # the same station started again gets other ids and another order
    again = start(client, student["headers"], "anamnese-brustschmerz").json()
    assert {o["id"] for o in again["station"]["steps"][0]["options"]}.isdisjoint({o["id"] for o in body["station"]["steps"][0]["options"]})
    # shuffled: the authored order puts the best sentence first, a learner must not be able to rely on that
    st = next(s for s in STATIONS if s["id"] == "anamnese-brustschmerz")
    positions = set()
    for _ in range(12):
        b = start(client, student["headers"], "anamnese-brustschmerz").json()
        best_id = option_token(b["attempt_id"], 0, next(i for i, o in enumerate(st["steps"][0]["options"]) if o["score"] == 2))
        positions.add([o["id"] for o in b["station"]["steps"][0]["options"]].index(best_id))
    assert len(positions) > 1  # the best sentence is not always in the same place


def test_practice_mode_gives_the_reason_at_once_and_a_perfect_run_scores_full(client, student, db):
    h = student["headers"]
    st = next(s for s in STATIONS if s["id"] == "anamnese-brustschmerz")
    aid = start(client, h, st["id"]).json()["attempt_id"]
    fb = client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": token_of(st, aid, 0, 0)}).json()
    assert fb["score"] == 0 and fb["why"]["en"] and fb["why"]["ar"] and fb["best_de"].startswith("Guten Tag")
    again = client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": token_of(st, aid, 0, 2)}).json()
    assert again["repeated"] is True and again["score"] == 0  # a step is answered once
    for i in range(1, len(st["steps"])):
        client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": i, "option": token_of(st, aid, i, 2)})
    res = client.post(f"/api/fsp/attempts/{aid}/finish", headers=h).json()["results"]
    assert res["points"] == 2 * (len(st["steps"]) - 1) and res["answered"] == len(st["steps"]) and res["rating"] == "strong" and len(res["review"]) == len(st["steps"])
    assert res["review"][0]["chosen"]["score"] == 0 and res["review"][0]["best"]["de"]
    row = db.scalar(select(FspAttempt).where(FspAttempt.id == aid))
    assert row.status == "completed" and row.score == res["score"]
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 1, "option": token_of(st, aid, 1, 2)}).status_code == 409


def test_an_option_id_of_another_attempt_is_refused(client, student):
    h = student["headers"]
    st = next(s for s in STATIONS if s["id"] == "anamnese-brustschmerz")
    a = start(client, h, st["id"]).json()["attempt_id"]
    b = start(client, h, st["id"]).json()["attempt_id"]
    assert client.post(f"/api/fsp/attempts/{a}/answer", headers=h, json={"step": 0, "option": token_of(st, b, 0, 2)}).status_code == 422


def test_the_phases_of_the_handover_are_sent_with_the_steps(client, premium):
    body = start(client, premium["headers"], "arzt-arzt-pneumonie").json()["station"]
    phases = [s["phase"]["en"] for s in body["steps"]]
    assert phases[0].startswith("Identification") and "Recommendation" in phases and "ISBAR" in body["intro"]["en"]
    assert all("phase" not in s for s in start(client, premium["headers"], "anamnese-brustschmerz").json()["station"]["steps"])


def test_without_practice_mode_the_answer_reveals_nothing(client, student):
    h = student["headers"]
    st = next(s for s in STATIONS if s["id"] == "anamnese-brustschmerz")
    aid = start(client, h, st["id"]).json()["attempt_id"]
    out = client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": token_of(st, aid, 0, 2), "coach": False}).json()
    assert out == {"step": 0, "recorded": True}


def test_unanswered_steps_count_zero_and_bad_input_is_refused(client, student):
    h = student["headers"]
    aid = start(client, h, "anamnese-brustschmerz").json()["attempt_id"]
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 99, "option": "abcd1234"}).status_code == 422
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=h, json={"step": 0, "option": "o1"}).status_code == 422
    res = client.post(f"/api/fsp/attempts/{aid}/finish", headers=h).json()["results"]
    assert res["points"] == 0 and res["rating"] == "needs_practice" and res["review"][0]["chosen"] is None


def test_an_attempt_belongs_to_its_learner(client, student):
    aid = start(client, student["headers"], "anamnese-brustschmerz").json()["attempt_id"]
    other = make_user(client, "FREE")
    assert client.get(f"/api/fsp/attempts/{aid}", headers=other["headers"]).status_code == 404
    assert client.post(f"/api/fsp/attempts/{aid}/answer", headers=other["headers"], json={"step": 0, "option": "abcd1234"}).status_code == 404


def test_the_content_is_never_sent_through_the_translation_layer(client, student):
    """German must stay German for an Arabic-speaking learner: the route is a plain one."""
    body = client.post("/api/fsp/stations/anamnese-brustschmerz/start", headers={**student["headers"], "X-Content-Language": "ar"}).json()
    assert "Guten Tag" in str(body["station"]["steps"][0]["options"])


def test_a_russian_station_is_played_like_the_others_with_its_language_marked(client, student, premium):
    items = {s["id"]: s for s in client.get("/api/fsp/stations", headers=student["headers"]).json()["items"]}
    ru = items["anamnez-golovnaya-bol"]
    assert ru["lang"] == "ru" and ru["locked"] is False and items["anamnese-brustschmerz"]["lang"] == "de"
    body = start(client, student["headers"], "anamnez-golovnaya-bol").json()
    assert body["station"]["lang"] == "ru" and re.search("[А-Яа-я]", body["station"]["steps"][0]["other"]["de"])  # the Russian text reaches the web app under the key it already reads
    st = next(s for s in STATIONS if s["id"] == "anamnez-golovnaya-bol")
    aid = body["attempt_id"]
    for i in range(len(st["steps"])):
        client.post(f"/api/fsp/attempts/{aid}/answer", headers=student["headers"], json={"step": i, "option": token_of(st, aid, i, 2)})
    res = client.post(f"/api/fsp/attempts/{aid}/finish", headers=student["headers"]).json()["results"]
    assert res["rating"] == "strong" and res["points"] == res["total"] and res["glossary"][0]["de"] == "головная боль"
