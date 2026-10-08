"""An exam block must be startable by whoever sees it: an exam brings its own questions, in the language they were written in."""

from __future__ import annotations

from sqlalchemy import select

from app.db.models import Question


def test_the_german_state_exam_can_be_started_by_an_english_speaking_learner(client, premium):
    items = {e["code"]: e for e in client.get("/api/exams", headers=premium["headers"]).json()["items"]}
    assert items["german-staatsexamen"]["question_count"] >= 5
    r = client.post("/api/practice/sessions", headers=premium["headers"], json={"mode": "timed", "exam_code": "german-staatsexamen", "count": 3})
    assert r.status_code == 201, r.text
    qs = r.json()["questions"]
    assert qs and all(q["language"] == "de" for q in qs)  # the Physikum is German; there is nothing English to give

    listed = client.get("/api/questions", params={"exam": "german-staatsexamen"}, headers=premium["headers"]).json()
    assert listed["total"] >= 5


def test_the_plain_question_bank_still_keeps_to_the_learners_languages(client, premium):
    items = client.get("/api/questions", params={"limit": 100}, headers=premium["headers"]).json()["items"]
    assert items and {q["language"] for q in items} == {"en"}


def test_an_english_exam_gives_a_russian_learner_the_english_questions(client, premium, db):
    client.put("/api/profile", json={"language": "ru"}, headers=premium["headers"])
    r = client.post("/api/practice/sessions", headers=premium["headers"], json={"mode": "practice", "exam_code": "usmle-step1", "count": 3})
    assert r.status_code == 201
    assert {q["language"] for q in r.json()["questions"]} == {"en"}
    client.put("/api/profile", json={"language": "en"}, headers=premium["headers"])
    assert db.scalar(select(Question.id).limit(1))
