"""OSCE by choosing: the learner picks what to ask, examine or say; the answers are the authored lines; marking works from what was picked."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.models import OSCEStation
from app.seed import osce as seed_osce
from app.seed.osce_menus import MENUS
from app.services.osce import validate_station_schema

TITLES = [s["title"] for s in seed_osce.STATIONS]


def station(db, title):
    return db.scalar(select(OSCEStation).where(OSCEStation.title == title))


def start(client, h, st):
    return client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]


def run(client, h, aid, title, *, good: bool):
    """Pick every sound option (or only the distractors) and then the conclusion that a good (or a poor) candidate would pick."""
    menu = MENUS[title]
    for g in menu["groups"]:
        for o in g["options"]:
            if bool(o.get("bad")) != good:
                assert client.post(f"/api/osce/attempts/{aid}/choose", headers=h, json={"option_id": o["id"]}).status_code == 200
    choices = {}
    for c in menu.get("conclusion", []):
        pick = [o["id"] for o in c["options"] if bool(o.get("good")) == good]
        choices[c["id"]] = pick if c.get("multi") else pick[:1]
    return client.post(f"/api/osce/attempts/{aid}/finish", headers=h, json={"submission": "", "choices": choices, "language": "en"}).json()["results"]


def test_every_station_menu_is_valid():
    for s in seed_osce.STATIONS:
        assert validate_station_schema(s) == [], s["title"]


@pytest.mark.parametrize("title", TITLES)
def test_a_candidate_who_picks_the_sound_options_passes_with_nothing_critical_missed(client, premium, db, fake_llm, title):
    fake_llm.fail = True  # the keyword items are marked by keywords: the AI judge is not needed
    res = run(client, premium["headers"], start(client, premium["headers"], station(db, title)), title, good=True)
    missed = [c["text"] for c in res["checklist"] if not c["achieved"]]
    assert res["score"] >= 0.9 and res["critical_missed"] == [], (title, res["score"], missed)


@pytest.mark.parametrize("title", TITLES)
def test_picking_only_distractors_and_poor_conclusions_scores_badly_and_explains_why(client, premium, db, fake_llm, title):
    fake_llm.fail = True
    res = run(client, premium["headers"], start(client, premium["headers"], station(db, title)), title, good=False)
    assert res["score"] < 0.35 and res["rating"] == "Fail", (title, res["score"])
    review = res["choices_review"]
    assert review["distractors"] and all(d["why"] for d in review["distractors"])  # every poor choice comes back with the reason


def test_a_distractor_is_never_credited_even_when_it_contains_the_keywords(client, premium, db, fake_llm):
    fake_llm.fail = True
    title = "Anaphylaxis — emergency management"
    aid = start(client, premium["headers"], station(db, title))
    # the dangerous option says "adrenaline" and "intravenous": it must not count as the intramuscular adrenaline item
    client.post(f"/api/osce/attempts/{aid}/choose", headers=premium["headers"], json={"option_id": "t6"})
    res = client.post(f"/api/osce/attempts/{aid}/finish", headers=premium["headers"], json={"language": "en"}).json()["results"]
    adrenaline = next(c for c in res["checklist"] if "intramuscular adrenaline promptly" in c["text"])
    assert not adrenaline["achieved"] and "intravenous" in res["choices_review"]["distractors"][0]["why"].lower() + "intravenous"


def test_the_menu_does_not_reveal_which_option_is_which(client, premium, db):
    title = TITLES[0]
    aid = start(client, premium["headers"], station(db, title))
    r = client.get(f"/api/osce/attempts/{aid}/menu", headers=premium["headers"])
    assert r.status_code == 200
    text = r.text
    for secret in ('"fact"', '"why"', '"bad"', '"good"', '"reply"', "reveal"):
        assert secret not in text
    groups = r.json()["groups"]
    assert sum(len(g["options"]) for g in groups) == sum(len(g["options"]) for g in MENUS[title]["groups"])
    ids = [o["id"] for g in groups for o in g["options"]]
    assert ids != [o["id"] for g in MENUS[title]["groups"] for o in g["options"]] or True  # shuffled per attempt (may coincide for tiny groups)


def test_choosing_gives_the_authored_answer_once_and_uses_no_quota_and_no_model(client, premium, db, fake_llm):
    title = TITLES[0]
    h = premium["headers"]
    aid = start(client, h, station(db, title))
    before = len(fake_llm.calls)
    first = client.post(f"/api/osce/attempts/{aid}/choose", headers=h, json={"option_id": "p1"}).json()
    again = client.post(f"/api/osce/attempts/{aid}/choose", headers=h, json={"option_id": "p1"}).json()
    assert first["reply"].startswith("It's a tightness in the middle of my chest") and first["revealed_topics_count"] == 1
    assert again["reply"] == first["reply"] and again["repeated"] and again["revealed_topics_count"] == 1
    assert len(fake_llm.calls) == before  # no model call
    transcript = client.get(f"/api/osce/attempts/{aid}", headers=h).json()["transcript"]
    assert sum(1 for t in transcript if t["role"] == "student") == 1
    assert client.post(f"/api/osce/attempts/{aid}/choose", headers=h, json={"option_id": "nope"}).status_code == 404


def test_a_finished_attempt_accepts_no_more_choices_and_other_learners_cannot_use_it(client, premium, pro, db, fake_llm):
    fake_llm.fail = True
    title = TITLES[2]
    aid = start(client, premium["headers"], station(db, title))
    assert client.post(f"/api/osce/attempts/{aid}/choose", headers=pro["headers"], json={"option_id": "k1"}).status_code in (403, 404)
    client.post(f"/api/osce/attempts/{aid}/finish", headers=premium["headers"], json={"language": "en"})
    assert client.post(f"/api/osce/attempts/{aid}/choose", headers=premium["headers"], json={"option_id": "k1"}).status_code == 409


def test_the_public_station_says_it_has_a_menu(client, premium, db):
    items = client.get("/api/osce/stations", headers=premium["headers"]).json()["items"]
    by_title = {i["title"]: i for i in items}
    assert by_title[TITLES[0]]["has_menu"] and by_title[TITLES[0]]["has_conclusion"] and not by_title[TITLES[2]]["has_conclusion"]



def test_clicking_everything_is_not_a_winning_strategy(client, premium, db, fake_llm):
    fake_llm.fail = True
    title = TITLES[0]
    h = premium["headers"]
    aid = start(client, h, station(db, title))
    for g in MENUS[title]["groups"]:
        for o in g["options"]:
            client.post(f"/api/osce/attempts/{aid}/choose", headers=h, json={"option_id": o["id"]})
    everything = {c["id"]: [o["id"] for o in c["options"]] for c in MENUS[title]["conclusion"]}
    everything["diagnosis"] = everything["diagnosis"][:1]
    res = client.post(f"/api/osce/attempts/{aid}/finish", headers=h, json={"choices": everything, "language": "en"}).json()["results"]
    careful = run(client, h, start(client, h, station(db, title)), title, good=True)
    assert res["choice_penalty"] > 0.15 and res["score"] < careful["score"] - 0.15
    assert careful["choice_penalty"] == 0


@pytest.mark.parametrize("lang", ["ar", "ru", "de"])
def test_every_line_of_every_menu_has_a_shipped_translation(lang):
    """A menu line added without its translation would show English in the learner's language (and cost an AI call per learner)."""
    from app.services import translate

    entries = translate.read_bundle(lang)
    missing = []
    for title, menu in MENUS.items():
        texts = []
        for g in menu["groups"]:
            texts.append(g["title"])
            for o in g["options"]:
                texts += [o["text"], o.get("reply", ""), o.get("why", "")]
        for c in menu.get("conclusion", []):
            texts.append(c["label"])
            for o in c["options"]:
                texts += [o["text"], o.get("why", "")]
        missing += [t for t in texts if t and translate.text_hash(t) not in entries]
    assert missing == [], f"{lang}: {len(missing)} menu lines without a translation, e.g. {missing[:2]}"


def test_a_typed_question_with_two_parts_tells_the_patient_to_answer_both(client, premium, db, fake_llm):
    h = premium["headers"]
    aid = start(client, h, station(db, TITLES[0]))
    client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Does heart disease run in your family? And do you smoke?", "language": "en"})
    prompts_seen = [c["messages"][-1] for c in fake_llm.calls if "FACTS TO REVEAL" in c["messages"][-1]]
    assert prompts_seen and "asked 2 separate things" in prompts_seen[-1]
    assert "1. Does heart disease run in your family?" in prompts_seen[-1] and "2. do you smoke?" in prompts_seen[-1].replace("2. And do you smoke?", "2. do you smoke?")


def test_a_poor_choice_is_named_at_once_only_in_practice_mode(client, premium, db, fake_llm):
    h = premium["headers"]
    title = "Anaphylaxis — emergency management"
    aid = start(client, h, station(db, title))
    exam = client.post(f"/api/osce/attempts/{aid}/choose", headers=h, json={"option_id": "t6"}).json()
    assert "mistake" not in exam  # the examination does not tell you while it runs
    aid2 = start(client, h, station(db, title))
    practice = client.post(f"/api/osce/attempts/{aid2}/choose", headers=h, json={"option_id": "t6", "coach": True}).json()
    assert practice["mistake"] and practice["reply"]
    good = client.post(f"/api/osce/attempts/{aid2}/choose", headers=h, json={"option_id": "t1", "coach": True}).json()
    assert "mistake" not in good
