from __future__ import annotations

import json
from datetime import timedelta

from sqlalchemy import select

from app.core.security import utcnow
from app.db.models import Message, PracticeSession, Progress, Question
from app.services import entitlements as ent
from app.services.questions import validate_structure
from tests.conftest import make_user

# =============================================================================== chat


def _sse(response) -> list[dict]:
    events = []
    for block in response.text.split("\n\n"):
        if block.startswith("data: "):
            events.append(json.loads(block[6:]))
    return events


def test_chat_persists_conversation_and_uses_history(client, premium, fake_llm):
    r1 = client.post("/api/chat", headers=premium["headers"], json={"message": "What is the first-line treatment for anaphylaxis?"}).json()
    cid = r1["conversation_id"]
    assert r1["message"]["role"] == "assistant" and r1["message"]["citations"]
    client.post("/api/chat", headers=premium["headers"], json={"message": "And where is it injected?", "conversation_id": cid})
    followup = [c for c in fake_llm.calls if not c["json"] and len(c["messages"]) >= 3][-1]
    assert "first-line treatment for anaphylaxis" in " ".join(followup["messages"])  # earlier turns are sent as context
    conv = client.get(f"/api/conversations/{cid}", headers=premium["headers"]).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant", "user", "assistant"]


def test_chat_streaming_events_and_final_validated_answer(client, premium, fake_llm):
    r = client.post("/api/chat/stream", headers=premium["headers"], json={"message": "Explain diabetic ketoacidosis"})
    assert r.headers["content-type"].startswith("text/event-stream")
    ev = _sse(r)
    kinds = [e["type"] for e in ev]
    assert kinds[0] == "meta" and "sources" in kinds and "token" in kinds and kinds[-1] == "done"
    streamed = "".join(e["text"] for e in ev if e["type"] == "token")
    final = next(e for e in ev if e["type"] == "answer")["answer"]
    assert "[S99]" in streamed and "[S99]" not in final  # raw stream may contain junk; the persisted answer is validated
    assert ev[-1]["message"]["content"] == final


def test_chat_regenerate_supersedes_previous_answer(client, premium, fake_llm, db):
    first = client.post("/api/chat", headers=premium["headers"], json={"message": "What is sepsis?"}).json()
    cid, mid = first["conversation_id"], first["message"]["id"]
    ev = _sse(client.post("/api/chat/regenerate/stream", headers=premium["headers"], json={"conversation_id": cid, "message_id": mid}))
    assert ev[-1]["type"] == "done" and ev[-1]["message"]["id"] != mid
    assert db.get(Message, mid).superseded
    conv = client.get(f"/api/conversations/{cid}", headers=premium["headers"]).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"] and conv["messages"][1]["id"] == ev[-1]["message"]["id"]


def test_feedback_bookmarks_rename_archive_delete_and_ownership(client, premium, fake_llm):
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "What is anaphylaxis?"}).json()
    cid, mid = r["conversation_id"], r["message"]["id"]
    h = premium["headers"]
    assert client.post(f"/api/messages/{mid}/feedback", headers=h, json={"rating": -1, "comment": "too vague", "category": "quality"}).status_code == 200
    assert client.post("/api/bookmarks", headers=h, json={"kind": "message", "ref_id": mid}).status_code == 201
    assert client.get("/api/bookmarks", headers=h).json()["items"][0]["preview"]
    conv = client.get(f"/api/conversations/{cid}", headers=h).json()
    assert conv["messages"][1]["bookmarked"] and conv["messages"][1]["feedback"] == -1
    assert client.patch(f"/api/conversations/{cid}", headers=h, json={"title": "Renamed"}).json()["title"] == "Renamed"
    assert client.get("/api/conversations", headers=h, params={"q": "Renamed"}).json()["total"] == 1
    assert client.patch(f"/api/conversations/{cid}", headers=h, json={"archived": True}).status_code == 200
    assert client.get("/api/conversations", headers=h).json()["total"] == 0
    intruder = make_user(client, "PREMIUM")["headers"]
    assert client.get(f"/api/conversations/{cid}", headers=intruder).status_code == 404
    assert client.post(f"/api/messages/{mid}/feedback", headers=intruder, json={"rating": 1}).status_code == 404
    assert client.post("/api/bookmarks", headers=intruder, json={"kind": "message", "ref_id": mid}).status_code == 404
    assert client.delete(f"/api/conversations/{cid}", headers=intruder).status_code == 404
    assert client.delete(f"/api/conversations/{cid}", headers=h).status_code == 204
    assert client.delete("/api/bookmarks", headers=h, params={"kind": "message", "ref_id": mid}).status_code == 204


def test_free_plan_is_basic_and_quota_limited(client, student, fake_llm, monkeypatch):
    monkeypatch.setitem(ent.QUOTAS["FREE"], "chat", 2)
    hard = "Explain the pathophysiology and management of heart failure in detail"
    r = client.post("/api/chat", headers=student["headers"], json={"message": hard}).json()
    assert r["message"]["meta"]["role"] != "reasoning"  # FREE never uses the strongest tier
    assert len(r["message"]["citations"]) <= 3
    assert client.post("/api/chat", headers=student["headers"], json={"message": "What is sepsis?"}).status_code == 200
    blocked = client.post("/api/chat", headers=student["headers"], json={"message": "What is asthma?"})
    assert blocked.status_code == 429 and blocked.json()["detail"]["code"] == "quota_exceeded"


def test_premium_gets_reasoning_role_for_hard_questions(client, premium, fake_llm):
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "A 64-year-old man with inferior STEMI is hypotensive. What is the next step?"}).json()
    assert r["message"]["meta"]["role"] == "reasoning"


def test_chat_language_follows_the_message_and_falls_back_to_profile(client, fake_llm):
    u = make_user(client, "PREMIUM", language="de")
    client.post("/api/chat", headers=u["headers"], json={"message": "ما هو علاج الأنافيلاكسيس؟"})
    assert any("Arabic" in c["system"] for c in fake_llm.calls if not c["json"])
    fake_llm.calls.clear()
    client.post("/api/chat", headers=u["headers"], json={"message": "What is sepsis?"})
    assert any("German" in c["system"] for c in fake_llm.calls if not c["json"])  # profile language when the message language is not distinctive


def test_chat_degrades_gracefully_when_model_is_down(client, premium, fake_llm):
    fake_llm.fail = True
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "What is the first-line treatment for anaphylaxis?"})
    assert r.status_code == 200
    m = r.json()["message"]
    assert m["provider"] == "extractive" and m["citations"] and m["content"].strip()


# =============================================================================== MCQ


def _pick(client, h, **params):
    return client.get("/api/questions", headers=h, params={"limit": 50, **params}).json()["items"]


def test_question_bank_requires_pro_and_hides_answers(client, student, pro):
    assert client.get("/api/questions", headers=student["headers"]).status_code == 403
    items = _pick(client, pro["headers"])
    assert items and all("correct_key" not in q and "explanation" not in q for q in items)
    assert client.get("/api/exams", headers=student["headers"]).json()["items"][0]["accessible"] is False


def test_answer_grading_explanation_and_progress(client, pro, db):
    q = _pick(client, pro["headers"], language="en")[0]
    with_key = db.get(Question, q["id"])
    wrong = next(o["key"] for o in with_key.options if o["key"] != with_key.correct_key)
    bad = client.post(f"/api/questions/{q['id']}/answer", headers=pro["headers"], json={"selected_key": wrong, "time_ms": 4200}).json()
    assert bad["correct"] is False and bad["correct_key"] == with_key.correct_key and len(bad["explanation"]) > 30
    good = client.post(f"/api/questions/{q['id']}/answer", headers=pro["headers"], json={"selected_key": with_key.correct_key}).json()
    assert good["correct"] is True
    row = db.scalar(select(Progress).where(Progress.user_id == pro["id"], Progress.subject_id == (with_key.subject_id or ""), Progress.topic_id == ""))
    assert row.questions_answered == 2 and row.questions_correct == 1 and 0 < row.mastery < 1
    assert client.post(f"/api/questions/{q['id']}/answer", headers=pro["headers"], json={"selected_key": "Z"}).status_code == 422


def test_exam_mode_hides_answers_until_finish(client, pro, db):
    r = client.post("/api/practice/sessions", headers=pro["headers"], json={"mode": "exam", "exam_code": "usmle-step2ck", "count": 4}).json()
    sid, qs = r["id"], r["questions"]
    assert len(qs) == 4 and r["time_limit_s"] and all("correct_key" not in q for q in qs)
    first = qs[0]
    ans = client.post(f"/api/questions/{first['id']}/answer", headers=pro["headers"], json={"selected_key": "A", "session_id": sid}).json()
    assert ans == {"recorded": True, "attempt_id": ans["attempt_id"]}  # no correctness leak during the exam
    assert client.post(f"/api/questions/{first['id']}/answer", headers=pro["headers"], json={"selected_key": "B", "session_id": sid}).status_code == 409
    state = client.get(f"/api/practice/sessions/{sid}", headers=pro["headers"]).json()
    assert state["answered"] == [first["id"]] and "correct_key" not in json.dumps(state["questions"])
    res = client.post(f"/api/practice/sessions/{sid}/finish", headers=pro["headers"]).json()
    assert res["total"] == 4 and res["answered"] == 1 and all("correct_key" in i and i["explanation"] for i in res["items"])
    assert 0 <= res["score"] <= 1
    assert client.post(f"/api/questions/{qs[1]['id']}/answer", headers=pro["headers"], json={"selected_key": "A", "session_id": sid}).status_code == 409


def test_timed_session_rejects_late_answers(client, pro, db):
    r = client.post("/api/practice/sessions", headers=pro["headers"], json={"mode": "timed", "count": 3, "time_limit_minutes": 5}).json()
    sess = db.get(PracticeSession, r["id"])
    sess.started_at = utcnow() - timedelta(minutes=10)
    db.commit()
    late = client.post(f"/api/questions/{r['questions'][0]['id']}/answer", headers=pro["headers"], json={"selected_key": "A", "session_id": r["id"]})
    assert late.status_code == 409 and "Time is over" in late.text


def test_practice_review_and_adaptive_are_part_of_the_pro_plan_and_a_free_learner_has_none_of_them(client, pro, premium, student):
    assert client.post("/api/practice/sessions", headers=pro["headers"], json={"mode": "practice", "count": 3}).status_code == 201
    assert client.post("/api/practice/sessions", headers=pro["headers"], json={"mode": "adaptive", "count": 3}).status_code == 201
    for mode in ("practice", "adaptive", "review"):
        assert client.post("/api/practice/sessions", headers=student["headers"], json={"mode": mode, "count": 3}).status_code == 403
    assert client.post("/api/practice/sessions", headers=premium["headers"], json={"mode": "adaptive", "count": 3}).status_code == 201


def test_review_mode_returns_previously_missed_questions(client, premium, db):
    h = premium["headers"]
    assert client.post("/api/practice/sessions", headers=h, json={"mode": "review", "count": 5}).status_code == 404  # nothing to review yet
    q = _pick(client, h, language="en")[0]
    key = db.get(Question, q["id"]).correct_key
    wrong = next(o["key"] for o in db.get(Question, q["id"]).options if o["key"] != key)
    client.post(f"/api/questions/{q['id']}/answer", headers=h, json={"selected_key": wrong})
    r = client.post("/api/practice/sessions", headers=h, json={"mode": "review", "count": 5}).json()
    assert [x["id"] for x in r["questions"]] == [q["id"]]


def test_adaptive_prefers_weak_subjects(client, premium, db, monkeypatch):
    h = premium["headers"]
    monkeypatch.setattr("app.api.mcq.random.random", lambda: 0.5)  # the picker's jitter is random by design; pin it so the test is deterministic
    weak = [q for q in _pick(client, h, language="en") if q["subject_id"]][0]
    for _ in range(3):  # fail one subject repeatedly so its mastery is low
        for q in [x for x in _pick(client, h, language="en") if x["subject_id"] == weak["subject_id"]][:3]:
            k = db.get(Question, q["id"])
            client.post(f"/api/questions/{q['id']}/answer", headers=h, json={"selected_key": next(o["key"] for o in k.options if o["key"] != k.correct_key)})
    r = client.post("/api/practice/sessions", headers=h, json={"mode": "adaptive", "count": 6, "language": "en"}).json()
    subjects = [q["subject_id"] for q in r["questions"]]
    assert weak["subject_id"] in subjects


def test_multilingual_question_bank_and_exam_architecture(client, pro):
    for lang in ("de", "ru", "ar"):
        items = _pick(client, pro["headers"], language=lang)
        assert items and all(q["language"] == lang for q in items)
    exams = {e["code"]: e for e in client.get("/api/exams", headers=pro["headers"]).json()["items"]}
    assert {"usmle-step1", "usmle-step2ck", "german-staatsexamen", "medical-school"} <= set(exams)
    assert exams["german-staatsexamen"]["question_count"] >= 5 and exams["usmle-step1"]["accessible"]


def test_structural_validation_catches_bad_questions():
    good = {"stem": "A 45-year-old man presents with sudden severe tearing chest pain radiating to the back. What is the diagnosis?", "options": [{"key": k, "text": t} for k, t in zip("ABCDE", ["Aortic dissection", "Myocardial infarction", "Pulmonary embolism", "Pericarditis", "Pneumothorax"])], "correct_key": "A", "explanation": "Tearing pain radiating to the back suggests aortic dissection, unlike the alternatives.", "difficulty": 3}
    assert validate_structure(good)[0] == []
    for mutate, needle in [
        (lambda q: q.update(correct_key="F"), "Correct answer key"),
        (lambda q: q.update(options=q["options"][:3]), "4 or 5 options"),
        (lambda q: q["options"][1].update(text="Aortic dissection"), "Duplicate"),
        (lambda q: q.update(explanation="short"), "Explanation"),
        (lambda q: q.update(stem="Too short"), "too short"),
        (lambda q: q.update(stem=good["stem"] + " Answer: Aortic dissection is the diagnosis."), "verbatim"),
    ]:
        bad = json.loads(json.dumps(good))
        mutate(bad)
        assert any(needle.lower() in i.lower() for i in validate_structure(bad)[0]), needle


def test_ai_generation_grounded_and_validated(client, premium, fake_llm):
    r = client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "acute coronary syndrome", "count": 1, "difficulty": 3})
    assert r.status_code == 201, r.text
    body = r.json()
    q = body["created"][0]
    assert q["status"] == "validated" and q["validation"]["llm_checked"] and q["validation"]["blind_solve"] == q["correct_key"]
    assert q["references"] and all(ref["source_id"] for ref in q["references"])  # references come from retrieved sources only
    # visible to its creator only until an admin approves it
    assert q["id"] in {x["id"] for x in _pick(client, premium["headers"])}
    assert q["id"] not in {x["id"] for x in _pick(client, make_user(client, "PREMIUM")["headers"])}


def test_ai_generation_disagreeing_solver_goes_to_review(client, premium, fake_llm):
    fake_llm.mcq_solver_key = "C"
    q = client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "acute coronary syndrome", "count": 1}).json()["created"][0]
    assert q["status"] == "pending_review" and any("Independent solver" in p for p in q["validation"]["problems"])


def test_ai_generation_ungrounded_or_unvalidatable_never_auto_validates(client, premium, fake_llm):
    q = client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "qzxv nonsense topic wxyz", "count": 1}).json()["created"]
    assert not q or q[0]["status"] != "validated" or q[0]["references"]
    fake_llm.fail = True
    body = client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "sepsis", "count": 1}).json()
    assert body["created"] == [] and body["error"]


def test_ai_generation_rejects_malformed_output(client, premium, fake_llm):
    fake_llm.mcq_payload = {"questions": [{"stem": "short", "options": [{"key": "A", "text": "x"}], "correct_key": "A", "explanation": ""}]}
    body = client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "sepsis", "count": 1}).json()
    assert body["created"] == [] and body["rejected"]


def test_generation_is_a_premium_feature_with_quota(client, pro, premium, fake_llm, monkeypatch):
    assert client.post("/api/mcq/generate", headers=pro["headers"], json={"topic": "sepsis"}).status_code == 403
    monkeypatch.setitem(ent.QUOTAS["PREMIUM"], "ai_generate", 1)
    assert client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "sepsis", "count": 1}).status_code == 201
    assert client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "sepsis", "count": 1}).status_code == 429
