"""Question reports: learners report, editors resolve."""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from app.db.models import Question, QuestionReport
from tests.conftest import make_user


@pytest.fixture(autouse=True)
def _clean(db):
    yield
    db.execute(delete(QuestionReport))
    db.commit()


def qid(db):
    return db.scalar(select(Question.id).where(Question.status == "approved"))


def test_a_learner_reports_a_question_once_and_the_queue_shows_it_to_editors_only(client, student, db):
    q = qid(db)
    r = client.post(f"/api/questions/{q}/report", headers=student["headers"], json={"kind": "wrong_answer", "message": "The keyed answer is not right: see the 2023 guideline"})
    assert r.status_code == 201 and r.json()["status"] == "open"
    assert client.post(f"/api/questions/{q}/report", headers=student["headers"], json={"kind": "typo"}).status_code == 409  # one open report per question
    editor = make_user(client, "FREE", role="editor")
    queue = client.get("/api/admin/question-reports", headers=editor["headers"]).json()
    assert queue["open"] == 1 and queue["items"][0]["kind"] == "wrong_answer" and queue["items"][0]["question"]["correct_key"]
    assert "message" in queue["items"][0] and student["email"] not in str(queue)  # the editors read the message, not the reporter's address
    assert client.get("/api/admin/question-reports", headers=student["headers"]).status_code == 403


def test_bad_input_and_unknown_questions_are_refused(client, student, db):
    q = qid(db)
    assert client.post(f"/api/questions/{q}/report", headers=student["headers"], json={"kind": "spam"}).status_code == 422
    assert client.post(f"/api/questions/{q}/report", headers=student["headers"], json={"kind": "typo", "message": "x" * 501}).status_code == 422
    assert client.post("/api/questions/no-such-question/report", headers=student["headers"], json={"kind": "typo"}).status_code == 404
    assert client.post(f"/api/questions/{q}/report", json={"kind": "typo"}).status_code == 401


def test_an_editor_resolves_a_report_and_it_leaves_the_open_queue(client, student, admin, db):
    q = qid(db)
    rid = client.post(f"/api/questions/{q}/report", headers=student["headers"], json={"kind": "unclear", "message": "Option C and D are the same"}).json()["id"]
    editor = make_user(client, "FREE", role="editor")
    res = client.patch(f"/api/admin/question-reports/{rid}", headers=editor["headers"], json={"status": "accepted", "note": "Will be fixed in the next content update"})
    assert res.status_code == 200 and res.json()["status"] == "accepted"
    assert client.get("/api/admin/question-reports", headers=editor["headers"]).json()["open"] == 0
    done = client.get("/api/admin/question-reports", headers=editor["headers"], params={"status": "accepted"}).json()["items"]
    assert done[0]["reviewer_note"].startswith("Will be fixed") and done[0]["resolved_at"]
    # after it is resolved the same learner can report the question again
    assert client.post(f"/api/questions/{q}/report", headers=student["headers"], json={"kind": "typo"}).status_code == 201
    assert client.patch(f"/api/admin/question-reports/{rid}", headers=student["headers"], json={"status": "fixed"}).status_code == 403
    assert client.patch("/api/admin/question-reports/none", headers=admin["headers"], json={"status": "fixed"}).status_code == 404


def test_the_daily_limit_of_reports(client, db, monkeypatch):
    from app.api import reports

    monkeypatch.setattr(reports, "MAX_PER_DAY", 2)
    u = make_user(client, "FREE")
    ids = list(db.scalars(select(Question.id).where(Question.status == "approved").limit(3)))
    codes = [client.post(f"/api/questions/{i}/report", headers=u["headers"], json={"kind": "typo"}).status_code for i in ids]
    assert codes == [201, 201, 429]
