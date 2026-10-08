"""Cases and OSCE stations are authored and keyword-marked in English. A learner who answers in Arabic, Russian or German must be marked on what they
MEANT: the free text is rendered in English (one model call) and matched against the authored terms, next to the original text."""

from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from app.db.models import ClinicalCase, OSCEStation
from app.services import translate

AR = {"X-Content-Language": "ar"}

DICTIONARY = {  # what the (fake) translator answers
    "احتشاء عضلة القلب الحاد في الجدار السفلي": "inferior ST elevation myocardial infarction",
    "الانسلاخ الأبهري": "aortic dissection",
    "الانصمام الرئوي": "pulmonary embolism",
    "أعطي الأسبرين وأحوله لقسطرة قلبية عاجلة": "give aspirin and urgent PCI in the cath lab",
    "هل الألم ينتشر إلى الذراع؟": "does the pain radiate to the arm?",
    "ECG بعد 10 دقائق": "ECG after 10 minutes",
    "متلازمة الشريان التاجي الحادة": "acute coronary syndrome",
}


def _translate(text: str) -> str:
    for ar, en in DICTIONARY.items():
        text = text.replace(ar, en)
    return text


@pytest.fixture
def translator(fake_llm, monkeypatch):
    original = fake_llm._respond
    seen: list[list[str]] = []

    def respond(system, messages, json_mode):
        if "select which patient facts" in system.lower():  # the patient understands the Arabic question: it is about radiation (fact f3)
            return json.dumps({"ids": ["f3"], "greeting": False})
        if "translate a medical learner" in system.lower():
            items = json.loads(messages[-1].content)["items"]
            seen.append(items)
            return json.dumps({"t": [_translate(i) for i in items]})
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", respond)
    return seen


def _case(db) -> ClinicalCase:
    return db.scalar(select(ClinicalCase).where(ClinicalCase.title.like("%shovelling%")))


# ------------------------------------------------------------------ the helper


def test_to_english_leaves_english_and_failures_alone(fake_llm):
    assert translate.to_english(["chest pain"], "en") == ["chest pain"]
    assert translate.to_english(["   "], "ru") == ["   "]
    fake_llm.fail = True
    assert translate.to_english(["احتشاء"], "ar") == ["احتشاء"]  # no model: the original comes back and matching just does what it did before


def test_to_english_rejects_a_translation_that_changes_a_number(fake_llm, monkeypatch):
    original = fake_llm._respond
    monkeypatch.setattr(fake_llm, "_respond", lambda s, m, j: json.dumps({"t": ["aspirin 500 mg"]}) if "translate a medical learner" in s.lower() else original(s, m, j))
    assert translate.to_english(["الأسبرين 300 ملغ"], "ar") == ["الأسبرين 300 ملغ"]


# ------------------------------------------------------------------ clinical cases


def test_an_arabic_differential_is_marked_by_meaning(client, premium, db, translator):
    h = premium["headers"]
    aid = client.post(f"/api/cases/{_case(db).id}/start", headers=h).json()["attempt_id"]
    for _ in range(4):  # presentation -> history -> examination -> investigations -> differential
        client.post(f"/api/case-attempts/{aid}/advance", headers=h)
    entries = ["احتشاء عضلة القلب الحاد في الجدار السفلي", "الانسلاخ الأبهري", "الانصمام الرئوي", "شيء غير معروف"]
    r = client.post(f"/api/case-attempts/{aid}/differential", headers={**h, **AR}, json={"entries": entries}).json()
    assert len(r["matched"]) == 3 and r["score"] > 0.5  # (the names come back in the learner's language, so count them rather than compare them)
    assert r["unrecognised"] == ["شيء غير معروف"]  # shown back exactly as typed
    assert translator and translator[0] == entries


def test_without_the_translation_the_same_answer_scores_zero_which_is_the_bug_this_fixes(client, premium, db, fake_llm):
    h = premium["headers"]
    fake_llm.fail = True
    aid = client.post(f"/api/cases/{_case(db).id}/start", headers=h).json()["attempt_id"]
    for _ in range(4):
        client.post(f"/api/case-attempts/{aid}/advance", headers=h)
    r = client.post(f"/api/case-attempts/{aid}/differential", headers={**h, **AR}, json={"entries": ["الانسلاخ الأبهري"]}).json()
    assert r["matched"] == []


def test_an_arabic_diagnosis_and_management_are_marked_by_meaning(client, premium, db, translator):
    h = premium["headers"]
    aid = client.post(f"/api/cases/{_case(db).id}/start", headers=h).json()["attempt_id"]
    for _ in range(4):
        client.post(f"/api/case-attempts/{aid}/advance", headers=h)
    client.post(f"/api/case-attempts/{aid}/differential", headers=h, json={"entries": ["Pulmonary embolism"]})
    client.post(f"/api/case-attempts/{aid}/advance", headers=h)
    d = client.post(f"/api/case-attempts/{aid}/diagnosis", headers={**h, **AR}, json={"text": "احتشاء عضلة القلب الحاد في الجدار السفلي"}).json()
    assert d["correct"] is True and d["score"] == 1.0
    client.post(f"/api/case-attempts/{aid}/advance", headers=h)
    m = client.post(f"/api/case-attempts/{aid}/management", headers={**h, **AR}, json={"text": "أعطي الأسبرين وأحوله لقسطرة قلبية عاجلة"}).json()
    assert len(m["covered"]) >= 2 and m["score"] > 0


def test_english_answers_do_not_cost_a_model_call(client, premium, db, translator):
    h = premium["headers"]
    aid = client.post(f"/api/cases/{_case(db).id}/start", headers=h).json()["attempt_id"]
    for _ in range(4):
        client.post(f"/api/case-attempts/{aid}/advance", headers=h)
    client.post(f"/api/case-attempts/{aid}/differential", headers=h, json={"entries": ["Pulmonary embolism"]})
    assert translator == []


def test_the_profile_language_is_used_when_the_client_sends_no_header(client, db, fake_llm, translator):
    from tests.conftest import make_user

    u = make_user(client, "PREMIUM", language="ar")
    aid = client.post(f"/api/cases/{_case(db).id}/start", headers=u["headers"]).json()["attempt_id"]
    for _ in range(4):
        client.post(f"/api/case-attempts/{aid}/advance", headers=u["headers"])
    r = client.post(f"/api/case-attempts/{aid}/differential", headers=u["headers"], json={"entries": ["الانسلاخ الأبهري"]}).json()
    assert r["matched"] == ["Aortic dissection"]


# ------------------------------------------------------------------ OSCE


def _finish_osce(client, h, db, submission: str) -> dict:
    st = db.scalar(select(OSCEStation).where(OSCEStation.title.like("%Chest tightness%")))
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    client.post(f"/api/osce/attempts/{aid}/message", headers={**h, **AR}, json={"text": "هل الألم ينتشر إلى الذراع؟"})
    r = client.post(f"/api/osce/attempts/{aid}/finish", headers={**h, **AR}, json={"language": "ar", "submission": submission}).json()
    return {c["id"]: c["achieved"] for c in (r.get("results") or r)["checklist"]}


def test_osce_marking_understands_a_candidate_who_wrote_in_arabic(client, premium, db, translator):
    done = _finish_osce(client, premium["headers"], db, "متلازمة الشريان التاجي الحادة")
    assert done["c16"] is True  # "states a working diagnosis of acute coronary syndrome": judged from the English rendering
    assert done["c4"] is True  # the fact the question elicited is credited whatever the language
    assert any("متلازمة الشريان التاجي الحادة" in " ".join(batch) for batch in translator)


def test_the_same_arabic_answer_without_the_translation_is_not_credited(client, premium, db, fake_llm):
    fake_llm.fail = True
    assert _finish_osce(client, premium["headers"], db, "متلازمة الشريان التاجي الحادة")["c16"] is False


def test_a_patient_reply_in_arabic_that_leaks_an_unapproved_fact_is_still_caught(client, premium, db, fake_llm, monkeypatch):
    st = db.scalar(select(OSCEStation).where(OSCEStation.title.like("%Chest tightness%")))
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond
    leak_ar = "هو ضيق في صدري، وأبي مات بنوبة قلبية في الستين وأنا أدخن خمس عشرة سيجارة وآخذ راميبريل وأتورفاستاتين."

    def respond(system, messages, json_mode):
        if "select which patient facts" in system.lower():
            return json.dumps({"ids": ["f1"], "greeting": False})
        if "role-playing a patient" in system.lower():
            return leak_ar
        if "translate a medical learner" in system.lower():  # the guard asks for the English rendering of the Arabic reply
            return json.dumps({"t": ["It is a tightness in my chest, and my father had a heart attack at sixty and I smoke fifteen cigarettes and take ramipril and atorvastatin."]})
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", respond)
    r = client.post(f"/api/osce/attempts/{aid}/message", headers={**h, **AR}, json={"text": "ما هي الأعراض؟", "language": "ar"}).json()
    assert r["reply"] != leak_ar and "ramipril" not in r["reply"].lower()


# ------------------------------------------------------------------ drug search


def test_a_drug_can_be_found_by_its_name_in_the_learners_language(client, pro, fake_llm, monkeypatch):
    original = fake_llm._respond
    asked: list[str] = []

    def respond(system, messages, json_mode):
        if "translate a medical learner" in system.lower():
            items = json.loads(messages[-1].content)["items"]
            asked.extend(items)
            return json.dumps({"t": [{"варфарин": "warfarin", "وارفارين": "warfarin"}.get(i, i) for i in items]})
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", respond)
    h = {**pro["headers"], "X-Content-Language": "ru"}
    ru = client.get("/api/drugs", headers=h, params={"q": "варфарин"}).json()["items"]
    ar = client.get("/api/drugs", headers={**pro["headers"], "X-Content-Language": "ar"}, params={"q": "وارفارين"}).json()["items"]
    assert [d["generic_name"] for d in ru] == ["warfarin"] == [d["generic_name"] for d in ar]
    asked.clear()
    assert client.get("/api/drugs", headers=pro["headers"], params={"q": "warfarin"}).json()["items"]
    assert asked == []  # a name that already matches costs no model call
    assert client.get("/api/drugs", headers=h, params={"q": "ничего-такого"}).json()["items"] == []  # and nothing is invented for an unknown word


# ---- a question that asks two things gets both answered

HISTORY = [
    {"id": "h1", "question": "Do you have a fever?", "answer": "Yes, 38.5 at night.", "keywords": ["fever", "temperature"]},
    {"id": "h2", "question": "When was your last period?", "answer": "Three weeks ago.", "keywords": ["period", "menstrual"]},
    {"id": "h3", "question": "Any cough?", "answer": "No cough.", "keywords": ["cough"]},
]


def test_a_compound_question_matches_every_part():
    from app.services import matching

    both = matching.best_items("Do you have a fever and when was your last period?", HISTORY)
    assert [i["id"] for i in both] == ["h1", "h2"] or [i["id"] for i in both] == ["h2", "h1"]
    assert [i["id"] for i in matching.best_items("When was your last period?", HISTORY)] == ["h2"]  # a single question still gets a single answer
    assert matching.is_compound("Any fever? Any cough?") and not matching.is_compound("Describe the pain")


def test_the_osce_patient_answers_the_keyword_part_and_asks_the_model_for_the_rest(client, premium, db, fake_llm):
    from app.services import osce

    st = db.scalar(__import__("sqlalchemy").select(osce.OSCEStation).where(osce.OSCEStation.station_type == "history"))
    facts = st.patient_state["facts"]
    dur = next((f for f in facts if f.get("topic") in ("time course", "duration", "radiation")), facts[-1])
    seen: dict = {}
    real = osce.select_facts_llm
    osce.select_facts_llm = lambda m, a, f, limit=3: (seen.setdefault("called", True) and [dur], False)
    try:
        class A:  # the attempt: only the transcript is read
            transcript: list = []
            revealed_topics: list = []
        out = osce.patient_reply(st, A(), "When did it start and how long does it last?", "en", {})
    finally:
        osce.select_facts_llm = real
    assert seen.get("called") and out["revealed_topics_count"] >= 1
