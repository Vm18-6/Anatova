"""A generated question that drifted off the requested topic is dropped, and the missing ones are asked for once more."""

from __future__ import annotations

import json

from app.services import questions as qsvc

TOPIC = "Euglycemic DKA with SGLT2 inhibitor"


def question(stem, explanation="An explanation of the answer."):
    return {"stem": stem, "options": [{"key": k, "text": t} for k, t in zip("ABCDE", ["Option one", "Option two", "Option three", "Option four", "Option five"])], "correct_key": "A", "explanation": explanation}


def test_a_question_that_shows_the_topics_words_is_relevant_and_one_about_something_else_is_not():
    on = question("A 54-year-old woman on empagliflozin presents with euglycemic DKA. Which SGLT2 inhibitor effect explains the normal glucose?")
    off = question("A pregnant woman with type 1 diabetes has a fasting glucose of 6.1 mmol/L. What is the target in pregnancy?")
    assert qsvc.topic_relevance(TOPIC, on) >= 0.75 and qsvc.topic_relevance(TOPIC, off) < qsvc.MIN_TOPIC_RELEVANCE


def test_a_topic_without_comparable_words_passes():
    assert qsvc.topic_relevance("", question("anything")) == 1.0
    assert qsvc.topic_relevance("القصور الكلوي", question("A 60-year-old man has CKD")) == 1.0  # another script: the words cannot be compared


def test_the_judge_keeps_a_question_that_is_about_the_topic_under_other_words(monkeypatch):
    monkeypatch.setattr(qsvc.llm, "complete_json", lambda *a, **k: ({"on_topic": True}, None))
    assert qsvc._on_topic("Acute coronary syndrome", question("A man has ST elevation in II, III and aVF: which artery?"))
    monkeypatch.setattr(qsvc.llm, "complete_json", lambda *a, **k: ({"on_topic": False}, None))
    assert not qsvc._on_topic("Acute coronary syndrome", question("What is the first-line drug for asthma?"))
    monkeypatch.setattr(qsvc.llm, "complete_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert qsvc._on_topic("x", question("y"))  # no judge: the question is kept


def test_off_topic_questions_are_dropped_and_asked_for_again(client, admin, fake_llm, monkeypatch):
    calls = {"gen": 0}
    on = question("A 54-year-old woman on empagliflozin has euglycemic DKA. What explains the normal glucose with this SGLT2 inhibitor?", "SGLT2 inhibitors increase urinary glucose loss, so DKA can occur with a near-normal glucose; the clue is ketonaemia and a high anion gap acidosis, not the glucose value.")
    off = question("A pregnant woman with type 1 diabetes: what is the fasting target?", "Pregnancy targets for fasting glucose are tighter than outside pregnancy because of the fetal risk of hyperglycaemia.")
    real = qsvc.llm.complete_json

    def fake_json(role, messages, **kw):
        text = messages[0].content if messages else ""
        if "Topic requested" in text:
            return {"on_topic": False}, None
        if "Write exactly" in text:
            calls["gen"] += 1
            return {"questions": [on]}, None
        if "question(s)" in text:
            calls["gen"] += 1
            return {"questions": [on, off]}, None
        return {"verdict": "agree"}, None  # the solver / other checks

    monkeypatch.setattr(qsvc.llm, "complete_json", fake_json)
    r = client.post("/api/admin/questions/generate", headers=admin["headers"], json={"topic": TOPIC, "count": 2, "difficulty": 3})
    qsvc.llm.complete_json = real
    assert r.status_code in (200, 201), r.text
    body = r.json()
    stems = [q["stem"] for q in body["created"]] if "created" in body else []
    assert calls["gen"] == 2  # the first attempt and one more for the dropped question
    assert any("off_topic" == x.get("reason") for x in body.get("rejected", [])) and all("pregnant woman" not in s for s in stems) and json.dumps(stems).count("empagliflozin") == 2


def test_flashcards_off_the_topic_are_dropped_and_asked_for_again(client, premium, fake_llm, monkeypatch):
    from app.api import flashcards as fc

    asked = []
    drift = {"cards": [{"front": "How does Ebola virus spread between people?", "back": "Through contact with body fluids of an infected person."},
                       {"front": "What is the first-line fluid in diabetic ketoacidosis?", "back": "Isotonic saline, given quickly at first."}]}
    again = {"cards": [{"front": "Which electrolyte is checked before starting insulin in diabetic ketoacidosis?", "back": "Potassium."}]}

    def fake_json(role, messages, **kw):
        text = messages[0].content if messages else ""
        if "Topic requested" in text:  # the judge
            return {"on_topic": False}, None
        asked.append("strict" if "drifted" in text else "first")
        return (again if "drifted" in text else drift), None

    monkeypatch.setattr(fc.llm, "complete_json", fake_json)
    r = client.post("/api/flashcards/generate", headers=premium["headers"], json={"topic": "diabetic ketoacidosis", "count": 2})
    assert r.status_code == 201, r.text
    fronts = [c["front"] for c in r.json()["created"]]
    assert asked == ["first", "strict"] and r.json()["off_topic_dropped"] == 1
    assert fronts == ["What is the first-line fluid in diabetic ketoacidosis?", "Which electrolyte is checked before starting insulin in diabetic ketoacidosis?"]


def test_flashcards_with_no_card_on_the_topic_do_not_cost_a_generation(client, premium, fake_llm, monkeypatch):
    from app.api import flashcards as fc

    monkeypatch.setattr(fc.llm, "complete_json", lambda role, messages, **kw: ({"on_topic": False}, None) if "Topic requested" in messages[0].content else ({"cards": [{"front": "How does Ebola spread?", "back": "Body fluids."}]}, None))
    r = client.post("/api/flashcards/generate", headers=premium["headers"], json={"topic": "pulmonary embolism", "count": 1})
    assert r.status_code == 503
