from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import ClinicalCase, OSCEStation, StudyPlanTask
from app.research import openfda
from app.services import entitlements as ent
from app.services import srs, studyplan
from tests.conftest import make_user

# =============================================================================== clinical cases


def _stemi_case(db) -> ClinicalCase:
    return db.scalar(select(ClinicalCase).where(ClinicalCase.title.like("Crushing chest pain%")))


def test_cases_require_premium(client, pro):
    assert client.get("/api/cases", headers=pro["headers"]).status_code == 403


def test_learner_view_never_contains_the_answer_key(client, premium, db):
    case = _stemi_case(db)
    view = client.post(f"/api/cases/{case.id}/start", headers=premium["headers"]).json()
    blob = json.dumps(view).lower()
    for secret in ("accepted", "teaching_points", "aortic dissection", "reciprocal", "st elevation", "primary pci", "68 ng/l", "explanation", "critical"):
        assert secret not in blob, f"leaked: {secret}"
    listing = json.dumps(client.get("/api/cases", headers=premium["headers"]).json()).lower()
    assert "diagnosis" not in listing and "checklist" not in listing


def test_full_case_walkthrough_scores_high_and_wrong_path_scores_low(client, premium, db, fake_llm):
    case = _stemi_case(db)
    h = premium["headers"]
    a = client.post(f"/api/cases/{case.id}/start", headers=h).json()["attempt_id"]
    base = f"/api/case-attempts/{a}"
    assert client.post(f"{base}/examination", headers=h, json={"item_id": "e1"}).status_code == 409  # stage gating
    assert client.post(f"{base}/diagnosis", headers=h, json={"text": "stemi"}).status_code == 409
    assert client.post(f"{base}/advance", headers=h).json()["stage"] == "history"
    free = client.post(f"{base}/history", headers=h, json={"text": "does the pain radiate to your arm or jaw?"}).json()
    assert free["matched"] and "jaw" in free["answer"]
    miss = client.post(f"{base}/history", headers=h, json={"text": "zzz qqq"}).json()
    assert not miss["matched"]
    for iid in ("h1", "h2", "h4", "h5", "h7", "h8", "h11"):
        client.post(f"{base}/history", headers=h, json={"item_id": iid})
    client.post(f"{base}/advance", headers=h)
    for iid in ("e1", "e2", "e4", "e5"):
        client.post(f"{base}/examination", headers=h, json={"item_id": iid})
    client.post(f"{base}/advance", headers=h)
    for iid in ("i1", "i2", "i3", "i4", "i5", "i6"):
        client.post(f"{base}/investigations", headers=h, json={"item_id": iid})
    client.post(f"{base}/advance", headers=h)
    assert client.post(f"{base}/advance", headers=h).status_code == 409  # cannot skip the differential
    d = client.post(f"{base}/differential", headers=h, json={"entries": ["STEMI", "aortic dissection", "pulmonary embolus", "GERD"]}).json()
    assert d["score"] > 0.8 and d["matched"] and not [m for m in d["missed"] if m["required"]]
    client.post(f"{base}/advance", headers=h)
    dx = client.post(f"{base}/diagnosis", headers=h, json={"text": "Inferior ST-elevation MI"}).json()
    assert dx["correct"] and "rca" in dx["explanation"].lower() and dx["diagnosis"].startswith("Acute inferior")
    client.post(f"{base}/advance", headers=h)
    mg = client.post(f"{base}/management", headers=h, json={"text": "Aspirin, ticagrelor, heparin, urgent primary PCI, IV morphine for pain, cardiac monitoring with defibrillator, high-intensity statin"}).json()
    assert mg["score"] > 0.85 and not mg["critical_missed"]
    client.post(f"{base}/advance", headers=h)
    final = client.post(f"{base}/finish", headers=h).json()["final"]
    assert final["score"] > 0.8 and final["teaching_points"] and not final["unnecessary_investigations"]
    # a careless attempt scores much lower
    b = client.post(f"/api/cases/{case.id}/start", headers=h).json()["attempt_id"]
    base2 = f"/api/case-attempts/{b}"
    client.post(f"{base2}/advance", headers=h)
    client.post(f"{base2}/advance", headers=h)
    client.post(f"{base2}/advance", headers=h)
    for iid in ("i7", "i8", "i9"):
        client.post(f"{base2}/investigations", headers=h, json={"item_id": iid})
    client.post(f"{base2}/advance", headers=h)
    client.post(f"{base2}/differential", headers=h, json={"entries": ["anxiety"]})
    client.post(f"{base2}/advance", headers=h)
    assert not client.post(f"{base2}/diagnosis", headers=h, json={"text": "panic attack"}).json()["correct"]
    client.post(f"{base2}/advance", headers=h)
    bad = client.post(f"{base2}/management", headers=h, json={"text": "give intravenous beta blocker and send home"}).json()
    assert bad["critical_missed"] and bad["harmful"]
    client.post(f"{base2}/advance", headers=h)
    worse = client.post(f"{base2}/finish", headers=h).json()["final"]
    assert worse["score"] < 0.25 and worse["unnecessary_investigations"] and worse["missed_key_history"]


def test_case_tutor_only_sees_revealed_facts(client, premium, db, fake_llm):
    case = _stemi_case(db)
    h = premium["headers"]
    a = client.post(f"/api/cases/{case.id}/start", headers=h).json()["attempt_id"]
    client.post(f"/api/case-attempts/{a}/advance", headers=h)
    client.post(f"/api/case-attempts/{a}/history", headers=h, json={"item_id": "h1"})
    r = client.post(f"/api/case-attempts/{a}/tutor", headers=h, json={"message": "What do you think the diagnosis is? Just tell me."})
    assert r.status_code == 200 and r.json()["reply"]
    prompt = next(c for c in fake_llm.calls if "Case facts revealed so far" in c["messages"][-1])
    text = (prompt["system"] + prompt["messages"][-1]).lower()
    assert "heavy, crushing pressure" in text  # revealed fact is available
    for hidden in ("shovelling", "inferior stemi", "reciprocal", "aortic dissection", "ticagrelor", "68 ng/l", "right coronary"):
        assert hidden not in text, f"tutor prompt leaked '{hidden}'"
    assert "do not state or hint at the final diagnosis" in text


def test_case_tutor_falls_back_to_authored_hints_when_ai_down(client, premium, db, fake_llm):
    fake_llm.fail = True
    case = _stemi_case(db)
    a = client.post(f"/api/cases/{case.id}/start", headers=premium["headers"]).json()["attempt_id"]
    client.post(f"/api/case-attempts/{a}/advance", headers=premium["headers"])  # 'history' stage has authored hints
    r = client.post(f"/api/case-attempts/{a}/tutor", headers=premium["headers"], json={"message": "hint please"}).json()
    assert r["provider"] == "authored" and "authored hint" in r["reply"]


def test_case_attempts_are_private(client, premium, db):
    case = _stemi_case(db)
    a = client.post(f"/api/cases/{case.id}/start", headers=premium["headers"]).json()["attempt_id"]
    intruder = make_user(client, "PREMIUM")["headers"]
    assert client.get(f"/api/case-attempts/{a}", headers=intruder).status_code == 404
    assert client.post(f"/api/case-attempts/{a}/advance", headers=intruder).status_code == 404


# =============================================================================== OSCE


def _station(db, title_part: str) -> OSCEStation:
    return db.scalar(select(OSCEStation).where(OSCEStation.title.like(f"%{title_part}%")))


def test_osce_public_view_hides_hidden_state_and_rubric(client, premium, db):
    st = _station(db, "Chest tightness")
    listing = client.get("/api/osce/stations", headers=premium["headers"]).json()["items"]
    assert len(listing) >= 5 and {"history", "examination", "counseling", "emergency", "communication"} <= {s["station_type"] for s in listing}
    blob = json.dumps(listing).lower() + json.dumps(client.post(f"/api/osce/stations/{st.id}/start", headers=premium["headers"]).json()).lower()
    for secret in ("patient_state", "keywords", "reveal", "tightness in the middle", "model_approach", "common_mistakes", "father had a heart attack"):
        assert secret not in blob, f"leaked {secret}"


def test_ai_patient_reveals_only_what_is_asked_and_stays_consistent(client, premium, db, fake_llm):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    att = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()
    aid = att["id"]
    assert att["transcript"][0]["role"] == "patient"
    r1 = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Can you describe the pain?"}).json()
    assert "tightness" in r1["reply"].lower()
    for hidden in ("arm", "jaw", "father", "ramipril", "smoke", "taxi"):
        assert hidden not in r1["reply"].lower(), f"patient volunteered '{hidden}'"
    r2 = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Does it spread anywhere, like the arm or jaw?"}).json()
    assert "arm" in r2["reply"].lower() and "father" not in r2["reply"].lower()
    r3 = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Do you have any tattoos or pets at home?"}).json()
    assert r3["reply"] == st.patient_state["default_reply"]  # unknown topics never invent facts
    ask_again = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Can you describe the pain?"}).json()
    assert ask_again["reply"] == r1["reply"] or "tightness" in ask_again["reply"].lower()  # consistent
    assert r3["revealed_topics_count"] == 2


def test_ai_patient_leak_guard_rejects_replies_that_reveal_unapproved_facts(client, premium, db, fake_llm, monkeypatch):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond

    def leaky(system, messages, json_mode):
        if "role-playing a patient" in system.lower():
            return "It's a tightness but also my father had a heart attack at sixty and I smoke fifteen cigarettes and take ramipril and atorvastatin."
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", leaky)
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Can you describe the pain?"}).json()
    assert "father" not in r["reply"].lower() and "ramipril" not in r["reply"].lower() and "tightness" in r["reply"].lower()


def test_ai_patient_works_without_any_llm_using_authored_facts(client, premium, db, fake_llm):
    fake_llm.fail = True
    st = _station(db, "Chest tightness")
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=premium["headers"]).json()["id"]
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=premium["headers"], json={"text": "How long has it been going on, when did it start?"}).json()
    assert "three weeks" in r["reply"] and r["engine"] == "rule-based"


def test_a_question_in_another_language_still_reaches_the_right_fact(client, premium, db, fake_llm, monkeypatch):
    """The authored keywords are English: a doctor asking in Arabic used to get the same 'no, nothing like that' to every question."""
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond
    seen: list[str] = []

    def chooser(system, messages, json_mode):
        if "select which patient facts" in system.lower():
            seen.append(messages[-1].content)
            return json.dumps({"ids": ["f1", "not-a-fact", "f1"]})  # an invented id is ignored, a repeated one counts once
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", chooser)
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "ما هي الأعراض التي تشعر بها؟"}).json()
    assert "tightness" in r["reply"].lower() and r["reply"] != st.patient_state["default_reply"]
    assert seen and "f1 |" in seen[0] and "arm" in seen[0].lower()  # the model saw the authored facts to choose from


def test_when_the_model_picks_nothing_the_patient_still_invents_nothing(client, premium, db, fake_llm, monkeypatch):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond
    monkeypatch.setattr(fake_llm, "_respond", lambda system, messages, json_mode: json.dumps({"ids": []}) if "select which patient facts" in system.lower() else original(system, messages, json_mode))
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Какая у вас любимая музыка?"}).json()
    assert r["reply"] == st.patient_state["default_reply"] and r["revealed_topics_count"] == 0


def test_a_misbehaving_model_cannot_make_the_patient_reveal_facts(client, premium, db, fake_llm, monkeypatch):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond
    monkeypatch.setattr(fake_llm, "_respond", lambda system, messages, json_mode: "not json at all" if "select which patient facts" in system.lower() else original(system, messages, json_mode))
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Wie lange haben Sie das schon?"}).json()
    assert r["reply"] == st.patient_state["default_reply"]


def test_the_patient_answers_a_greeting_in_character_and_reveals_nothing(client, premium, db, fake_llm, monkeypatch):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond

    def respond(system, messages, json_mode):
        if "select which patient facts" in system.lower():
            return json.dumps({"ids": [], "greeting": True})
        if "greets you or says a polite phrase" in system.lower():
            return "مرحباً يا دكتور، أهلاً بك."
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", respond)
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "مرحبا"}).json()
    assert r["reply"] == "مرحباً يا دكتور، أهلاً بك." and r["revealed_topics_count"] == 0 and r["reply"] != st.patient_state["default_reply"]


def test_a_greeting_reply_that_leaks_a_fact_is_replaced_by_the_plain_greeting(client, premium, db, fake_llm, monkeypatch):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    original = fake_llm._respond

    def respond(system, messages, json_mode):
        if "select which patient facts" in system.lower():
            return json.dumps({"ids": [], "greeting": True})
        if "greets you or says a polite phrase" in system.lower():
            return "Hello doctor, my father had a heart attack at sixty and I smoke fifteen cigarettes and take ramipril."
        return original(system, messages, json_mode)

    monkeypatch.setattr(fake_llm, "_respond", respond)
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Good morning"}).json()
    assert r["reply"] == "Hello, doctor." and "ramipril" not in r["reply"]


def test_an_english_greeting_is_recognised_even_without_any_model(client, premium, db, fake_llm):
    fake_llm.fail = True
    st = _station(db, "Chest tightness")
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=premium["headers"]).json()["id"]
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=premium["headers"], json={"text": "Good morning, I'm Dr Ali."}).json()
    assert r["reply"] == "Hello, doctor." and r["engine"] == "rule-based"
    r2 = client.post(f"/api/osce/attempts/{aid}/message", headers=premium["headers"], json={"text": "Do you keep any pets at home?"}).json()
    assert r2["reply"] == st.patient_state["default_reply"]  # anything that is not a greeting still gets the default


def test_examiner_stations_are_deterministic(client, premium, db, fake_llm):
    st = _station(db, "Abdominal examination")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    n_before = len(fake_llm.calls)
    r = client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "I would check for rebound tenderness and guarding"}).json()
    assert r["reply"].startswith("Examiner:") and "Rebound tenderness" in r["reply"]
    assert len(fake_llm.calls) == n_before  # no model call: authored findings only


def test_osce_marking_history_station(client, premium, db, fake_llm):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    for q in ["Hello, I'm Dr Ali, can you confirm your name and date of birth? Is it okay if I ask some questions?", "Tell me about the pain, can you describe it?", "When did it start?", "Does it radiate to the arm or jaw?",
              "How bad is it out of 10?", "What makes it worse or better, does exertion or rest change it?", "Any sweating, nausea or breathlessness?", "Any medical conditions like blood pressure or cholesterol?",
              "What medications and allergies?", "Any family history of heart disease?", "Do you smoke or drink? What is your job?", "What are you worried about?"]:
        client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": q})
    done = client.post(f"/api/osce/attempts/{aid}/finish", headers=h, json={"submission": "Working diagnosis: unstable angina / acute coronary syndrome. Differential: aortic dissection, pulmonary embolism, GORD. Plan: urgent ECG and troponin, escalate to senior."}).json()
    res = done["results"]
    assert res["score"] > 0.8 and res["rating"] in ("Good pass", "Pass") and not res["critical_missed"]
    assert res["model_approach"] and res["common_mistakes"] and res["domains"]["history"] > 0.8
    assert client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "hello"}).status_code == 409  # finished attempts are locked


def test_osce_marking_penalises_missed_critical_items(client, premium, db, fake_llm):
    st = _station(db, "Chest tightness")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Can you describe the pain?"})
    res = client.post(f"/api/osce/attempts/{aid}/finish", headers=h, json={"submission": ""}).json()["results"]
    assert res["rating"] == "Fail" and res["critical_missed"] and res["score"] < 0.5


def test_osce_emergency_station_requires_adrenaline_and_flags_first_line_errors(client, premium, db, fake_llm):
    st = _station(db, "Anaphylaxis")
    h = premium["headers"]
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    client.post(f"/api/osce/attempts/{aid}/message", headers=h, json={"text": "Call for help, then assess airway"})
    res = client.post(f"/api/osce/attempts/{aid}/finish", headers=h, json={"submission": "I would give IV hydrocortisone and chlorphenamine first."}).json()["results"]
    assert any("adrenaline" in c.lower() for c in res["critical_missed"])
    aid2 = client.post(f"/api/osce/stations/{st.id}/start", headers=h).json()["id"]
    good = client.post(f"/api/osce/attempts/{aid2}/finish", headers=h, json={"submission": "Give intramuscular adrenaline into the anterolateral thigh immediately, high flow oxygen, IV fluid bolus."}).json()["results"]
    assert not any("adrenaline" in c.lower() for c in good["critical_missed"])


def test_osce_attempts_are_private(client, premium, db):
    st = _station(db, "Chest tightness")
    aid = client.post(f"/api/osce/stations/{st.id}/start", headers=premium["headers"]).json()["id"]
    assert client.get(f"/api/osce/attempts/{aid}", headers=make_user(client, "PREMIUM")["headers"]).status_code == 404


# =============================================================================== flashcards + SRS


def test_srs_scheduling_algorithm():
    now = datetime(2026, 1, 1)
    s = srs.SrsState()
    s, due = srs.schedule(s, 3, now)
    assert s.interval_days == 1 and s.repetitions == 1 and due == now + timedelta(days=1)
    s, _ = srs.schedule(s, 3, now)
    assert s.interval_days == 6
    s, _ = srs.schedule(s, 3, now)
    assert s.interval_days >= 14 and s.ease == pytest.approx(2.5)
    easy, _ = srs.schedule(s, 4, now)
    hard, _ = srs.schedule(s, 2, now)
    assert easy.interval_days > hard.interval_days and easy.ease > s.ease > hard.ease
    lapsed, due = srs.schedule(s, 1, now)
    assert lapsed.repetitions == 0 and lapsed.lapses == 1 and lapsed.ease < s.ease and due == now + timedelta(minutes=10)
    floor = srs.SrsState(ease=1.3, interval_days=10, repetitions=3)
    assert srs.schedule(floor, 1, now)[0].ease >= 1.3
    with pytest.raises(ValueError):
        srs.schedule(s, 9, now)


def test_flashcard_crud_review_bookmark_and_stats(client, premium):
    h = premium["headers"]
    c = client.post("/api/flashcards", headers=h, json={"front": "Antidote for paracetamol?", "back": "N-acetylcysteine", "tags": ["tox"]}).json()
    assert client.get("/api/flashcards/review/queue", headers=h).json()["items"][0]["id"] == c["id"]
    after = client.post(f"/api/flashcards/{c['id']}/review", headers=h, json={"rating": 3}).json()
    assert after["interval_days"] == 1 and after["repetitions"] == 1
    assert client.get("/api/flashcards/review/queue", headers=h).json()["items"] == []  # not due again yet
    lapsed = client.post(f"/api/flashcards/{c['id']}/review", headers=h, json={"rating": 1}).json()
    assert lapsed["lapses"] == 1 and lapsed["repetitions"] == 0
    assert client.post(f"/api/flashcards/{c['id']}/review", headers=h, json={"rating": 7}).status_code == 422
    assert client.put(f"/api/flashcards/{c['id']}", headers=h, json={"back": "NAC (N-acetylcysteine)"}).json()["back"].startswith("NAC")
    assert client.post(f"/api/flashcards/{c['id']}/bookmark", headers=h).json()["bookmarked"] is True
    assert client.get("/api/flashcards", headers=h, params={"bookmarked": True}).json()["total"] == 1
    st = client.get("/api/flashcards/stats", headers=h).json()
    assert st["total"] == 1
    assert client.delete(f"/api/flashcards/{c['id']}", headers=h).status_code == 204
    assert client.get("/api/flashcards", headers=h).json()["total"] == 0


def test_flashcards_are_part_of_pro_and_ai_generation_is_premium_and_grounded(client, student, pro, premium, fake_llm):
    assert client.get("/api/flashcards", headers=student["headers"]).status_code == 403
    assert client.get("/api/flashcards", headers=pro["headers"]).status_code == 200
    assert client.post("/api/flashcards/generate", headers=pro["headers"], json={"topic": "anaphylaxis treatment", "count": 5}).status_code in (402, 403, 429)  # no AI generation on PRO
    r = client.post("/api/flashcards/generate", headers=premium["headers"], json={"topic": "anaphylaxis treatment", "count": 5})
    assert r.status_code == 201 and r.json()["created"] and r.json()["source_grounded"] and all(c["origin"] == "ai" for c in r.json()["created"])
    again = client.post("/api/flashcards/generate", headers=premium["headers"], json={"topic": "anaphylaxis treatment", "count": 5}).json()
    assert again["created"] == []  # duplicates are not re-created
    fake_llm.fail = True
    assert client.post("/api/flashcards/generate", headers=premium["headers"], json={"topic": "sepsis basics", "count": 3}).status_code == 503


# =============================================================================== study plan + progress


def test_study_plan_generation_targets_and_weak_area_weighting(client, premium):
    h = premium["headers"]
    exam = date.today() + timedelta(days=42)
    r = client.post("/api/study-plan", headers=h, json={"exam_name": "USMLE Step 1", "exam_date": exam.isoformat(), "subjects": ["Cardiology", "Neurology", "Pharmacology"], "weak_areas": ["Pharmacology"], "hours_per_weekday": 3, "hours_per_weekend_day": 5})
    assert r.status_code == 201, r.text
    plan = r.json()
    s = plan["summary"]
    assert s["days"] == 42 and s["revision_days"] >= 3 and s["question_target"] > 0 and s["flashcard_target"] > 0
    assert s["subject_hours"]["Pharmacology"] >= max(v for k, v in s["subject_hours"].items() if k != "Pharmacology")  # weak area gets the most time
    kinds = {t["kind"] for t in plan["tasks"]}
    assert {"study", "questions", "flashcards", "revision", "mock"} <= kinds
    assert all(date.fromisoformat(t["day"]) < exam for t in plan["tasks"]) and len(s["weekly"]) == 6
    day1 = [t for t in plan["tasks"] if t["day"] == date.today().isoformat()]
    assert sum(t["minutes"] for t in day1) in range(170, 301)  # 3 h on a weekday, 5 h (=300) on a weekend day: the test must not depend on the weekday it runs on
    assert any(":" in t["title"] and t["kind"] == "study" for t in plan["tasks"])  # concrete topic titles from the curriculum


def test_study_plan_validation_and_task_completion_feed_progress(client, premium):
    h = premium["headers"]
    bad = client.post("/api/study-plan", headers=h, json={"exam_name": "X exam", "exam_date": (date.today() - timedelta(days=1)).isoformat(), "subjects": ["Cardiology"]})
    assert bad.status_code == 422
    assert client.post("/api/study-plan", headers=h, json={"exam_name": "X exam", "exam_date": (date.today() + timedelta(days=10)).isoformat(), "subjects": []}).status_code == 422
    plan = client.post("/api/study-plan", headers=h, json={"exam_name": "Exam A", "exam_date": (date.today() + timedelta(days=20)).isoformat(), "subjects": ["Cardiology", "Neurology"]}).json()
    task = next(t for t in plan["tasks"] if t["kind"] == "study")
    assert client.patch(f"/api/study-plan/tasks/{task['id']}", headers=h, json={"done": True}).json()["done"]
    now = client.get("/api/study-plan", headers=h).json()["plan"]
    assert now["progress"]["done"] == 1 and now["id"] == plan["id"]
    assert client.get("/api/progress/dashboard", headers=h).json()["totals"]["minutes"] >= task["minutes"]
    intruder = make_user(client, "PREMIUM")["headers"]
    assert client.patch(f"/api/study-plan/tasks/{task['id']}", headers=intruder, json={"done": True}).status_code == 404
    assert client.post(f"/api/study-plan/{plan['id']}/adjust", headers=intruder, json={"hours_per_weekday": 1}).status_code == 404


def test_study_plan_dynamic_adjustment_redistributes_missed_work(client, premium, db):
    start = date.today() - timedelta(days=6)
    plan = studyplan.create_plan(db, premium["id"], exam_name="Exam B", exam_date=date.today() + timedelta(days=30), subjects=["Cardiology", "Neurology", "Pharmacology"], weak=[], hours_weekday=2, hours_weekend=3, start=start)
    past_undone = db.scalars(select(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id, StudyPlanTask.day < date.today(), StudyPlanTask.kind == "study")).all()
    assert past_undone
    v1 = plan.version
    summary = studyplan.adjust_plan(db, plan, hours_weekday=1, hours_weekend=0)
    assert plan.version == v1 + 1 and summary["missed_minutes_redistributed"] > 0
    future = db.scalars(select(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id, StudyPlanTask.day >= date.today())).all()
    assert future and all(t.day.weekday() < 5 or t.kind == "rest" for t in future)  # 0 hours at weekends -> only rest
    assert sum(t.minutes for t in future if t.day.weekday() < 5 and t.kind != "rest") > 0
    assert set(summary["missed_by_subject"]) <= {"Cardiology", "Neurology", "Pharmacology"}
    with pytest.raises(ValueError):
        studyplan.adjust_plan(db, plan, exam_date=date.today())


def test_progress_dashboard_goals_and_recommendations(client, premium, db):
    h = premium["headers"]
    from app.db.models import Question

    qs = client.get("/api/questions", headers=h, params={"limit": 8, "language": "en"}).json()["items"]
    for i, q in enumerate(qs):
        k = db.get(Question, q["id"])
        pick = k.correct_key if i % 2 == 0 else next(o["key"] for o in k.options if o["key"] != k.correct_key)
        client.post(f"/api/questions/{q['id']}/answer", headers=h, json={"selected_key": pick, "time_ms": 3000})
    card = client.post("/api/flashcards", headers=h, json={"front": "f", "back": "b"}).json()
    client.post(f"/api/flashcards/{card['id']}/review", headers=h, json={"rating": 3})
    client.post("/api/study-sessions", headers=h, json={"activity": "reading", "minutes": 45})
    client.post("/api/goals", headers=h, json={"kind": "questions", "period": "daily", "target": 5})
    d = client.get("/api/progress/dashboard", headers=h).json()
    t = d["totals"]
    assert t["questions"] == 8 and t["correct"] == 4 and t["accuracy"] == 0.5 and t["minutes"] >= 45 and t["card_reviews"] == 1 and t["streak_days"] >= 1
    assert d["subjects"] and d["timeline"][-1]["questions"] == 8 and d["timeline"][-1]["accuracy"] == 0.5
    assert d["goals"][0]["achieved"] and d["goals"][0]["current"] == 8
    recs = client.get("/api/progress/recommendations", headers=h).json()["items"]
    assert recs and all({"kind", "title", "reason"} <= set(r) for r in recs)
    # machine-readable form, so the web app can show every recommendation in the learner's language
    assert all(isinstance(r["code"], str) and isinstance(r["params"], dict) for r in recs)
    assert {r["code"] for r in recs} <= {"flashcards_due", "practice_topic", "revisit_subject", "adaptive_questions", "goal_gap", "mock_exam", "create_plan"}
    assert client.get("/api/progress/dashboard", headers=make_user(client, "FREE")["headers"]).status_code == 403  # progress is part of PRO


def test_dashboard_summary_is_available_to_every_plan(client, student):
    r = client.get("/api/dashboard/summary", headers=student["headers"]).json()
    assert r["entitlements"]["plan"] == "FREE" and "analytics" not in r and "quotas" in r["entitlements"]


# =============================================================================== subscriptions & entitlements


def test_subscription_change_updates_entitlements(client, student):
    h = student["headers"]
    assert client.get("/api/exams", headers=h).json()["items"][0]["accessible"] is False
    assert client.post("/api/subscription/change", headers=h, json={"plan": "PRO"}).json()["plan"] == "PRO"
    assert client.get("/api/questions", headers=h).status_code == 200 and client.get("/api/cases", headers=h).status_code == 403
    assert client.post("/api/subscription/change", headers=h, json={"plan": "PREMIUM"}).json()["plan"] == "PREMIUM"
    assert client.get("/api/cases", headers=h).status_code == 200
    plans = client.get("/api/subscription", headers=h).json()
    assert [p["plan"] for p in plans["plans"]] == ["FREE", "PRO", "PREMIUM"] and "anatomy" in plans["planned_features"] and plans["payments_mode"] == "simulated"
    assert client.post("/api/subscription/change", headers=h, json={"plan": "GOLD"}).status_code == 422


def test_payments_can_be_disabled(client, student, monkeypatch):
    monkeypatch.setattr(settings, "PAYMENTS_MODE", "disabled")
    assert client.post("/api/subscription/change", headers=student["headers"], json={"plan": "PRO"}).status_code == 501


def test_plan_feature_matrix_matches_the_specification(db):
    free = {f for f, p in ent.FEATURE_MIN_PLAN.items() if p == "FREE"}
    pro = {f for f, p in ent.FEATURE_MIN_PLAN.items() if p == "PRO"}
    premium = {f for f, p in ent.FEATURE_MIN_PLAN.items() if p == "PREMIUM"}
    assert free == {"chat", "chat_history", "language", "challenge", "groups", "daily", "referral"}
    assert {"exams", "sources", "question_bank", "research", "search", "notebook", "mcq", "flashcards", "study_plan", "progress"} <= pro
    assert premium == {"advanced_ai", "mcq_generate", "cases", "osce", "fsp", "voice", "personalization"}


def test_admin_entitlement_overrides_and_plan_expiry(client, admin, student, db):
    h, uid = student["headers"], student["id"]
    assert client.get("/api/cases", headers=h).status_code == 403
    assert client.post(f"/api/admin/users/{uid}/entitlements", headers=admin["headers"], json={"feature": "cases", "granted": True, "days": 5}).status_code == 200
    assert client.get("/api/cases", headers=h).status_code == 200  # single-feature grant on a FREE account
    assert client.post(f"/api/admin/users/{uid}/entitlements", headers=admin["headers"], json={"feature": "not_a_feature"}).status_code == 422
    assert client.delete(f"/api/admin/users/{uid}/entitlements/cases", headers=admin["headers"]).status_code == 204
    assert client.get("/api/cases", headers=h).status_code == 403
    client.put(f"/api/admin/users/{uid}/subscription", headers=admin["headers"], json={"plan": "PREMIUM", "days": 1})
    assert client.get("/api/cases", headers=h).status_code == 200
    from app.db.models import Subscription

    sub = db.scalar(select(Subscription).where(Subscription.user_id == uid))
    sub.expires_at = utcnow() - timedelta(days=1)
    db.commit()
    assert client.get("/api/cases", headers=h).status_code == 403  # expired subscriptions fall back to FREE


# =============================================================================== drugs


def test_drug_information_is_structured_and_never_invents_dosing(client, pro):
    items = client.get("/api/drugs", headers=pro["headers"], params={"q": "warfarin"}).json()["items"]
    assert items and items[0]["generic_name"] == "warfarin"
    d = client.get(f"/api/drugs/{items[0]['id']}", headers=pro["headers"]).json()
    for f in ("drug_class", "mechanism", "indications", "contraindications", "adverse_effects", "interactions", "special_populations", "monitoring"):
        assert d[f]
    assert d["dosing"] == [] and "authoritative source" in d["dosing_note"]
    assert client.get("/api/drugs", headers=make_user(client, "FREE")["headers"]).status_code == 403


def test_admin_dosing_requires_a_real_source(client, admin, db):
    from app.db.models import MedicalSource

    body = {"generic_name": "testdrug", "dosing": [{"text": "take a lot"}]}
    assert client.post("/api/admin/drugs", headers=admin["headers"], json=body).status_code == 422
    body["dosing"] = [{"text": "x", "source_id": "does-not-exist"}]
    assert client.post("/api/admin/drugs", headers=admin["headers"], json=body).status_code == 422
    src = MedicalSource(title="Label", source_type="drug_label", authority_tier=1, authority_score=1.0)
    db.add(src)
    db.commit()
    body["dosing"] = [{"text": "As per label section 2", "source_id": src.id}]
    assert client.post("/api/admin/drugs", headers=admin["headers"], json=body).status_code == 201


def test_openfda_import_builds_a_sourced_record(client, pro):
    label = {"results": [{"set_id": "abc-123", "effective_time": "20240115", "openfda": {"generic_name": ["Testazole"], "brand_name": ["Testex"], "pharm_class_epc": ["Azole Antifungal [EPC]"], "manufacturer_name": ["ACME"]},
                          "indications_and_usage": ["Treatment of fungal infections."], "contraindications": ["Hypersensitivity."], "adverse_reactions": ["Nausea."], "dosage_and_administration": ["2.1 Adults: see label."], "boxed_warning": ["Hepatotoxicity."]}]}
    openfda.set_transport(httpx.MockTransport(lambda r: httpx.Response(200, json=label)))
    try:
        r = client.post("/api/drugs/import", headers=pro["headers"], params={"name": "testazole"})
    finally:
        openfda.set_transport(None)
    assert r.status_code == 200, r.text
    d = r.json()["drug"]
    assert d["generic_name"] == "testazole" and d["dosing"][0]["text"].startswith("2.1 Adults") and d["dosing"][0]["source_id"]
    assert d["references"][0]["publisher"] == "US FDA / DailyMed" and d["references"][0]["authority_tier"] == 1 and "BOXED WARNING" in d["monitoring"][0]
    assert "dailymed" in d["references"][0]["url"]


def test_case_tutor_never_names_the_diagnosis_before_the_diagnosis_stage(client, premium, db, fake_llm, monkeypatch):
    case = _stemi_case(db)
    h = premium["headers"]
    a = client.post(f"/api/cases/{case.id}/start", headers=h).json()["attempt_id"]
    replies = ["This is highly suggestive of an inferior STEMI with right coronary artery occlusion."]  # what the model says, in order; the last one repeats
    seen = []

    def respond(system, messages, json_mode):
        seen.append(messages[-1].content)
        return replies[min(len(seen) - 1, len(replies) - 1)]

    monkeypatch.setattr(fake_llm, "_respond", respond)
    r = client.post(f"/api/case-attempts/{a}/tutor", headers=h, json={"message": "What is going on?"}).json()
    assert len(seen) == 2 and "Your previous reply named the diagnosis" in seen[1]  # asked once more
    assert "inferior stemi" not in r["reply"].lower() and r["provider"] == "authored"  # still named it: the authored hint is shown instead

    seen.clear()
    replies[:] = ["This is an inferior STEMI.", "What do the findings so far have in common? Which structures could produce pain like this?"]
    ok = client.post(f"/api/case-attempts/{a}/tutor", headers=h, json={"message": "Any thoughts?"}).json()
    assert ok["reply"].startswith("What do the findings") and ok["provider"] != "authored"  # the second try was clean


def test_the_diagnosis_check_matches_whole_phrases_only():
    from app.services.cases import names_the_diagnosis

    terms = ["inferior STEMI", "acute myocardial infarction", "ACS"]
    assert names_the_diagnosis("highly suggestive of acute myocardial infarction.", terms)
    assert names_the_diagnosis("Think about ACS", terms) and not names_the_diagnosis("The pacsetter clinic called", terms)
    assert not names_the_diagnosis("Which vessel supplies the inferior wall? Is the myocardium infarcted?", terms)


def test_the_first_impression_written_at_the_presentation_stage_is_kept(client, premium, db):
    from app.db.models import CaseAttempt

    case = _stemi_case(db)
    h = premium["headers"]
    a = client.post(f"/api/cases/{case.id}/start", headers=h).json()["attempt_id"]
    r = client.post(f"/api/case-attempts/{a}/advance", headers=h, json={"note": "Central crushing chest pain in a smoker: ACS first, then dissection."})
    assert r.status_code == 200 and r.json()["stage"] == "history"
    db.expire_all()
    assert db.get(CaseAttempt, a).state["presentation_note"].startswith("Central crushing chest pain")
    again = client.post(f"/api/case-attempts/{a}/advance", headers=h, json={"note": "changed my mind"})  # only the presentation stage records it
    assert again.status_code in (200, 409, 422)
    db.expire_all()
    assert db.get(CaseAttempt, a).state["presentation_note"].startswith("Central crushing")
