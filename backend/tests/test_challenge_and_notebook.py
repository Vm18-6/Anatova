"""The weekly challenge (same questions for everyone, one attempt, fair ranking, private) and the mistake notebook."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from app.api import challenge as ch
from app.core.security import utcnow
from app.db.models import ChallengeEntry, ChallengeWeek, Question, QuestionAttempt
from tests.conftest import make_user


@pytest.fixture(autouse=True)
def _clean_challenge(db):
    """The test database is shared: every test starts with no challenge week and no entries."""
    db.execute(delete(ChallengeEntry))
    db.execute(delete(ChallengeWeek))
    db.commit()
    yield


def keys_for(db, questions):
    return {q["id"]: db.get(Question, q["id"]).correct_key for q in questions}


def test_the_week_key_and_the_end_of_the_week():
    from datetime import datetime, timezone

    d = datetime(2026, 10, 14, 15, 30, tzinfo=timezone.utc)  # a Wednesday
    assert ch.week_key(d) == "2026-W42" and ch.week_end(d) == datetime(2026, 10, 19, tzinfo=timezone.utc)
    assert ch.week_key(datetime(2026, 12, 31, tzinfo=timezone.utc)) == "2026-W53"


def test_everyone_gets_the_same_ten_questions_and_no_answers_are_sent(client, student, db):
    a = client.post("/api/challenge/start", headers=student["headers"], json={}).json()
    other = make_user(client, "FREE")
    b = client.post("/api/challenge/start", headers=other["headers"], json={}).json()
    assert len(a["questions"]) == 10 and [q["id"] for q in a["questions"]] == [q["id"] for q in b["questions"]]
    assert all("correct_key" not in q and "explanation" not in q for q in a["questions"])
    # asking again (a reload) returns the same ten and does not restart the clock
    again = client.post("/api/challenge/start", headers=student["headers"], json={}).json()
    assert again["started_at"] == a["started_at"] and [q["id"] for q in again["questions"]] == [q["id"] for q in a["questions"]]


def test_a_submission_is_scored_by_the_server_once_and_ranked_by_score_then_time(client, student, db):
    other = make_user(client, "FREE")
    third = make_user(client, "FREE")
    qs = client.post("/api/challenge/start", headers=student["headers"], json={"nickname": "Anna K"}).json()["questions"]
    client.post("/api/challenge/start", headers=other["headers"], json={"nickname": "Omar"})
    client.post("/api/challenge/start", headers=third["headers"], json={"nickname": "Lena"})
    right = keys_for(db, qs)
    wrong = {i: next(k for k in "ABCDE" if k != right[i]) for i in right}

    ten = client.post("/api/challenge/submit", headers=student["headers"], json={"answers": right}).json()
    assert ten["correct"] == 10 and ten["total"] == 10 and ten["rank"] == 1 and all(r["correct"] for r in ten["review"]) and ten["review"][0]["explanation"] is not None
    half = {i: (right[i] if n < 5 else wrong[i]) for n, i in enumerate(right)}
    five = client.post("/api/challenge/submit", headers=other["headers"], json={"answers": half}).json()
    assert five["correct"] == 5 and five["rank"] == 2
    zero = client.post("/api/challenge/submit", headers=third["headers"], json={"answers": {}}).json()
    assert zero["correct"] == 0 and zero["rank"] == 3
    assert client.post("/api/challenge/submit", headers=student["headers"], json={"answers": right}).status_code == 409  # one attempt
    assert client.post("/api/challenge/start", headers=student["headers"], json={}).status_code == 409


def test_a_tie_on_score_is_broken_by_the_shorter_time(client, student, db):
    other = make_user(client, "FREE")
    qs = client.post("/api/challenge/start", headers=student["headers"], json={"nickname": "Slow"}).json()["questions"]
    client.post("/api/challenge/start", headers=other["headers"], json={"nickname": "Fast"})
    right = keys_for(db, qs)
    for e in db.scalars(select(ChallengeEntry)):  # the server measures the time from the start: move the starts apart
        e.started_at = utcnow() - timedelta(seconds=300 if e.user_id == student["id"] else 60)
    db.commit()
    client.post("/api/challenge/submit", headers=student["headers"], json={"answers": right})
    client.post("/api/challenge/submit", headers=other["headers"], json={"answers": right})
    top = client.get("/api/challenge/leaderboard", headers=student["headers"]).json()["top"]
    assert [t["nickname"] for t in top] == ["Fast", "Slow"] and top[0]["time_s"] < top[1]["time_s"]


def test_the_leaderboard_shows_only_the_chosen_nickname(client, student, db):
    qs = client.post("/api/challenge/start", headers=student["headers"], json={"nickname": "Dr. Anna"}).json()["questions"]
    client.post("/api/challenge/submit", headers=student["headers"], json={"answers": keys_for(db, qs)})
    board = client.get("/api/challenge/leaderboard", headers=student["headers"])
    assert board.status_code == 200
    text = board.text
    assert "Dr. Anna" in text and student["email"] not in text and "Test User" not in text and "user_id" not in text
    assert board.json()["me"]["rank"] == 1
    cur = client.get("/api/challenge/current", headers=student["headers"]).json()
    assert cur["state"] == "done" and cur["rank"] == 1 and cur["participants"] == 1 and cur["nickname"] == "Dr. Anna"


@pytest.mark.parametrize("nick", ["a", "x" * 40, "me@example.com", "visit http://x.co", "www.site.com", "<script>"])
def test_unsuitable_nicknames_are_refused(client, student, nick):
    assert client.post("/api/challenge/start", headers=student["headers"], json={"nickname": nick}).status_code == 422


def test_a_nickname_in_arabic_is_accepted_and_never_translated(client, student, db):
    r = client.post("/api/challenge/start", headers={**student["headers"], "X-Content-Language": "de"}, json={"nickname": "أحمد علي"})
    assert r.status_code == 200
    assert client.get("/api/challenge/current", headers=student["headers"]).json()["nickname"] == "أحمد علي"


def test_answers_in_the_challenge_feed_the_notebook_and_the_progress(client, student, db):
    qs = client.post("/api/challenge/start", headers=student["headers"], json={}).json()["questions"]
    right = keys_for(db, qs)
    answers = {i: (k if n else next(x for x in "ABCDE" if x != k)) for n, (i, k) in enumerate(right.items())}  # the first one wrong
    client.post("/api/challenge/submit", headers=student["headers"], json={"answers": answers})
    att = list(db.scalars(select(QuestionAttempt).where(QuestionAttempt.user_id == student["id"], QuestionAttempt.mode == "challenge")))
    assert len(att) == 10 and sum(1 for a in att if not a.is_correct) == 1


def test_the_challenge_is_free_for_everyone_but_the_notebook_is_not(client, student, pro):
    assert client.get("/api/challenge/current", headers=student["headers"]).status_code == 200
    assert client.get("/api/notebook", headers=student["headers"]).status_code == 403
    assert client.get("/api/notebook", headers=pro["headers"]).status_code == 200


# ============================================================================================ the mistake notebook


def attempt(db, user_id, qid, correct, minutes_ago):
    q = db.get(Question, qid)
    key = q.correct_key if correct else next(k for k in "ABCDE" if k != q.correct_key)
    db.add(QuestionAttempt(user_id=user_id, question_id=qid, selected_key=key, is_correct=correct, mode="practice", created_at=utcnow() - timedelta(minutes=minutes_ago)))
    db.commit()


def approved_ids(db, n):
    return list(db.scalars(select(Question.id).where(Question.status == "approved", Question.language == "en").order_by(Question.id).limit(n)))


def test_a_mistake_stays_in_the_notebook_until_it_is_right_twice_in_a_row(client, pro, db):
    qa, qb, qc = approved_ids(db, 3)
    uid = pro["id"]
    attempt(db, uid, qa, False, 50)   # wrong once, nothing since: open
    attempt(db, uid, qb, False, 40)   # wrong, then right once: still open
    attempt(db, uid, qb, True, 30)
    attempt(db, uid, qc, False, 20)   # wrong, then right twice: out of the notebook
    attempt(db, uid, qc, True, 10)
    attempt(db, uid, qc, True, 5)
    nb = client.get("/api/notebook", headers=pro["headers"]).json()
    ids = [i["id"] for i in nb["items"]]
    assert set(ids) == {qa, qb} and nb["summary"] == {"open": 2, "mastered": 1, "answered": 3}
    first = next(i for i in nb["items"] if i["id"] == qa)
    assert first["correct_key"] and first["explanation"] is not None and first["my_key"] != first["correct_key"] and first["wrong_count"] == 1
    assert ids[0] == qb  # the most recent mistake first


def test_the_notebook_does_not_show_the_answers_of_a_running_exam_block(client, pro, db):
    from app.db.models import PracticeSession

    q = approved_ids(db, 1)[0]
    sess = PracticeSession(user_id=pro["id"], mode="timed", question_ids=[q])
    db.add(sess)
    db.commit()
    db.add(QuestionAttempt(user_id=pro["id"], question_id=q, session_id=sess.id, selected_key="A", is_correct=False, mode="timed"))
    db.commit()
    assert client.get("/api/notebook", headers=pro["headers"]).json()["items"] == []  # the block is not finished: its answers stay hidden
    sess.finished_at = utcnow()
    db.commit()
    assert [i["id"] for i in client.get("/api/notebook", headers=pro["headers"]).json()["items"]] == [q]


def test_the_weak_topics_are_listed_with_their_accuracy(client, pro, db):
    qs = list(db.scalars(select(Question).where(Question.status == "approved", Question.language == "en", Question.topic_id.is_not(None)).limit(40)))
    topic = qs[0].topic_id
    same = [q for q in qs if q.topic_id == topic][:3]
    for q in same:
        attempt(db, pro["id"], q.id, False, 10)
    nb = client.get("/api/notebook", headers=pro["headers"]).json()
    weak = next(w for w in nb["weak_topics"] if w["topic_id"] == topic)
    assert weak["open"] == len(same) and weak["accuracy"] == 0.0 and weak["topic"]


def test_a_practice_session_is_made_of_the_open_mistakes_and_topped_up_from_the_same_topic(client, pro, db):
    q = db.scalar(select(Question).where(Question.status == "approved", Question.language == "en", Question.topic_id.is_not(None)))
    attempt(db, pro["id"], q.id, False, 5)
    r = client.post("/api/notebook/practice", headers=pro["headers"], json={"count": 5})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["mode"] == "review" and q.id in [x["id"] for x in body["questions"]] and all("correct_key" not in x for x in body["questions"])
    assert 1 <= len(body["questions"]) <= 5
    assert all(x["topic_id"] == q.topic_id for x in body["questions"])
    no_top_up = client.post("/api/notebook/practice", headers=pro["headers"], json={"count": 5, "top_up": False}).json()
    assert [x["id"] for x in no_top_up["questions"]] == [q.id]


def test_nothing_to_practise_is_a_clear_404(client, db):
    fresh = make_user(client, "PRO")
    assert client.post("/api/notebook/practice", headers=fresh["headers"], json={}).status_code == 404


def test_flashcards_can_be_made_from_the_open_mistakes_once(client, pro, db):
    from app.db.models import Flashcard

    qa, qb = approved_ids(db, 2)
    attempt(db, pro["id"], qa, False, 20)
    attempt(db, pro["id"], qb, False, 10)
    first = client.post("/api/notebook/cards", headers=pro["headers"], json={}).json()
    assert first == {"created": 2, "already_had": 0}
    again = client.post("/api/notebook/cards", headers=pro["headers"], json={}).json()
    assert again == {"created": 0, "already_had": 2}
    cards = list(db.scalars(select(Flashcard).where(Flashcard.user_id == pro["id"], Flashcard.origin == "notebook")))
    assert len(cards) == 2 and all(c.back.startswith(db.get(Question, qa).correct_key) or c.back for c in cards) and all("A." in c.front for c in cards)
    # the cards are in the learner's deck, due now, and a PRO learner can review them
    queue = client.get("/api/flashcards/review/queue", headers=pro["headers"]).json()["items"]
    assert len(queue) >= 2
    other = make_user(client, "FREE")
    assert client.post("/api/notebook/cards", headers=other["headers"], json={}).status_code == 403


def test_the_open_mistakes_can_be_exported_for_anki_and_for_a_spreadsheet(client, pro, db):
    import csv as csvlib
    import io

    qa, qb = approved_ids(db, 2)
    attempt(db, pro["id"], qa, False, 20)
    attempt(db, pro["id"], qb, False, 10)
    anki = client.get("/api/notebook/export", headers=pro["headers"]).json()
    assert anki["count"] == 2 and anki["filename"].endswith(".txt") and anki["content"].startswith("#separator:tab")
    data_lines = [ln for ln in anki["content"].splitlines() if ln and not ln.startswith("#")]
    assert len(data_lines) == 2 and all(ln.count(chr(9)) == 2 and "<br>" in ln for ln in data_lines)  # three fields, line breaks as HTML
    sheet = client.get("/api/notebook/export", headers=pro["headers"], params={"format": "csv"}).json()
    assert sheet["content"].startswith("\ufeff") and sheet["mime"].startswith("text/csv")
    rows = list(csvlib.reader(io.StringIO(sheet["content"].lstrip("\ufeff"))))
    assert rows[0] == ["front", "back", "tag"] and len(rows) == 3 and "A." in rows[1][0]
    assert client.get("/api/notebook/export", headers=pro["headers"], params={"format": "pdf"}).status_code == 422
    assert client.get("/api/notebook/export", headers=make_user(client, "FREE")["headers"]).status_code == 403
