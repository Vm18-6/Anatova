"""The case of the day (same for everyone, a streak) and study groups (a code, a private weekly ranking)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import delete, select

from app.api import daily as dl
from app.db.models import ChallengeEntry, ChallengeWeek, DailyAnswer, GroupMember, Question, QuestionAttempt, StudyGroup
from tests.conftest import make_user


def d(n):
    return date(2026, 10, n)


def test_the_streak_counts_days_in_a_row_and_survives_until_the_end_of_the_next_day():
    assert dl.streaks(set(), d(10)) == (0, 0)
    assert dl.streaks({d(8), d(9), d(10)}, d(10)) == (3, 3)
    assert dl.streaks({d(8), d(9)}, d(10)) == (2, 2)      # today is still open: the streak is alive
    assert dl.streaks({d(7), d(8)}, d(10)) == (0, 2)      # a whole day was missed
    assert dl.streaks({d(1), d(2), d(3), d(5)}, d(5)) == (1, 3)
    assert dl.streaks({d(10)}, d(10)) == (1, 1)


def test_everyone_gets_the_same_case_without_the_answer_and_answers_once(client, student, db):
    other = make_user(client, "FREE")
    a = client.get("/api/daily", headers=student["headers"]).json()
    b = client.get("/api/daily", headers=other["headers"]).json()
    assert a["question"]["id"] == b["question"]["id"] and a["answered"] is False and a["result"] is None and a["streak"] == 0
    assert "correct_key" not in a["question"] and "explanation" not in a["question"]
    q = db.get(Question, a["question"]["id"])
    wrong = next(k for k in "ABCDE" if k != q.correct_key and any(o["key"] == k for o in q.options))
    r = client.post("/api/daily/answer", headers=student["headers"], json={"selected_key": wrong}).json()
    assert r["correct"] is False and r["correct_key"] == q.correct_key and r["streak"] == 1 and r["best_streak"] == 1
    assert client.post("/api/daily/answer", headers=student["headers"], json={"selected_key": q.correct_key}).status_code == 409
    again = client.get("/api/daily", headers=student["headers"]).json()
    assert again["answered"] is True and again["result"]["your_key"] == wrong and again["result"]["correct_key"] == q.correct_key and again["last7"][-1] is True
    att = db.scalar(select(QuestionAttempt).where(QuestionAttempt.user_id == student["id"], QuestionAttempt.mode == "daily"))
    assert att and att.is_correct is False  # it feeds the progress and the mistake notebook
    assert client.post("/api/daily/answer", headers=other["headers"], json={"selected_key": "Z"}).status_code == 422


def test_the_streak_of_a_learner_with_earlier_days(client, student, db):
    today = dl.today()
    q = dl.question_of(db, today)
    for n in (1, 2, 3):
        db.add(DailyAnswer(user_id=student["id"], day=today - timedelta(days=n), question_id=q.id, selected_key="A", is_correct=False))
    db.commit()
    cur = client.get("/api/daily", headers=student["headers"]).json()
    assert cur["streak"] == 3 and cur["answered"] is False  # three days in a row, today still open
    client.post("/api/daily/answer", headers=student["headers"], json={"selected_key": "A"})
    assert client.get("/api/daily", headers=student["headers"]).json()["streak"] == 4


# ================================================================================================================= groups


@pytest.fixture
def clean(db):
    yield
    db.execute(delete(GroupMember))
    db.execute(delete(StudyGroup))
    db.execute(delete(ChallengeEntry))
    db.execute(delete(ChallengeWeek))
    db.commit()


def make(client, user, name="Class of 2028"):
    return client.post("/api/groups", headers=user["headers"], json={"name": name})


def test_a_group_has_a_code_others_can_join_with_in_any_case(client, student, clean):
    g = make(client, student)
    assert g.status_code == 201
    body = g.json()
    assert len(body["code"]) == 6 and body["members"] == 1 and body["owner"] is True and not set(body["code"]) & set("01OIL")
    other = make_user(client, "FREE")
    joined = client.post("/api/groups/join", headers=other["headers"], json={"code": body["code"].lower()})
    assert joined.status_code == 200 and joined.json()["members"] == 2 and joined.json()["owner"] is False
    assert client.post("/api/groups/join", headers=other["headers"], json={"code": body["code"]}).json()["members"] == 2  # joining twice changes nothing
    assert client.post("/api/groups/join", headers=other["headers"], json={"code": "ZZZZZZ"}).status_code == 404
    assert [x["name"] for x in client.get("/api/groups", headers=other["headers"]).json()["items"]] == ["Class of 2028"]


def test_names_and_limits_are_enforced(client, student, clean):
    assert make(client, student, "ab").status_code == 422
    assert make(client, student, "<script>x</script>").status_code == 422
    for i in range(3):
        assert make(client, student, f"Group number {i}").status_code == 201
    assert make(client, student, "One too many").status_code == 409


def test_only_members_see_the_ranking_and_it_shows_only_members_under_their_nicknames(client, student, db, clean):
    member = make_user(client, "FREE")
    stranger = make_user(client, "FREE")
    g = make(client, student).json()
    client.post("/api/groups/join", headers=member["headers"], json={"code": g["code"]})
    for u, nick in ((student, "Anna"), (member, "Omar"), (stranger, "Outsider")):
        qs = client.post("/api/challenge/start", headers=u["headers"], json={"nickname": nick}).json()["questions"]
        keys = {q["id"]: db.get(Question, q["id"]).correct_key for q in qs}
        client.post("/api/challenge/submit", headers=u["headers"], json={"answers": keys if nick != "Omar" else {}})
    board = client.get(f"/api/groups/{g['id']}/leaderboard", headers=student["headers"])
    assert board.status_code == 200
    top = board.json()["top"]
    assert [t["nickname"] for t in top] == ["Anna", "Omar"] and top[0]["me"] is True and "Outsider" not in board.text
    assert student["email"] not in board.text
    assert client.get(f"/api/groups/{g['id']}/leaderboard", headers=stranger["headers"]).status_code == 404  # a stranger cannot even tell it exists
    assert client.post(f"/api/groups/{g['id']}/leave", headers=stranger["headers"]).status_code == 404


def test_leaving_passes_the_group_on_and_the_last_member_closes_it(client, student, db, clean):
    other = make_user(client, "FREE")
    g = make(client, student).json()
    client.post("/api/groups/join", headers=other["headers"], json={"code": g["code"]})
    assert client.delete(f"/api/groups/{g['id']}", headers=other["headers"]).status_code == 403  # only the owner deletes
    assert client.post(f"/api/groups/{g['id']}/leave", headers=student["headers"]).status_code == 204
    mine = client.get("/api/groups", headers=other["headers"]).json()["items"]
    assert mine[0]["owner"] is True and mine[0]["members"] == 1
    assert client.post(f"/api/groups/{g['id']}/leave", headers=other["headers"]).status_code == 204
    assert db.get(StudyGroup, g["id"]) is None
    g2 = make(client, student, "Another group").json()
    assert client.delete(f"/api/groups/{g2['id']}", headers=student["headers"]).status_code == 204
