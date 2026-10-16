"""The administrator's growth numbers: the funnel, the activity and the feature use, computed from existing tables."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.core.security import utcnow
from app.db.models import DailyAnswer, ManualSubscriptionRequest, Question, QuestionAttempt, Subscription, User
from app.services import growth
from tests.conftest import make_user


def step(rep, name):
    return next(f for f in rep["funnel"] if f["step"].startswith(name))


def test_the_funnel_counts_the_signups_who_did_something_came_back_asked_and_paid(client, admin, db):
    now = utcnow() + timedelta(days=500)  # far from the other tests' users: only this cohort falls inside the window
    qid = db.scalar(select(Question.id).where(Question.status == "approved"))
    a, b, c, d = (make_user(client, "FREE") for _ in range(4))
    for u, days_old in ((a, 20), (b, 20), (c, 3), (d, 20)):
        row = db.get(User, u["id"])
        row.created_at, row.email_verified = now - timedelta(days=days_old), u is not c
    db.commit()

    def did(u, days_after, mode="practice"):
        created = db.get(User, u["id"]).created_at
        db.add(QuestionAttempt(user_id=u["id"], question_id=qid, selected_key="A", is_correct=True, mode=mode, created_at=created + timedelta(days=days_after, hours=1)))
        db.commit()

    did(a, 0); did(a, 8)        # active on the first day and in days 7-14
    did(b, 0)                   # active on the first day only
    did(d, 0); did(d, 1)        # active twice
    db.add(ManualSubscriptionRequest(user_id=d["id"], requested_plan="PRO"))
    sub = db.scalar(select(Subscription).where(Subscription.user_id == d["id"]))
    sub.plan, sub.source, sub.status, sub.expires_at = "PRO", "admin", "active", now + timedelta(days=10)
    db.commit()

    rep = growth.report(db, 30, now=now)
    assert rep["cohort"] == 4
    assert step(rep, "Signed up")["users"] == 4
    assert step(rep, "Confirmed")["users"] == 3
    assert step(rep, "Did something")["users"] == 3 and step(rep, "Did something")["rate"] == 0.75
    assert step(rep, "Came back")["users"] == 2          # a and d (b did something on one day only)
    d7 = step(rep, "Active in days 7-14")
    assert d7["users"] == 1 and d7["of"] == 3 and d7["rate"] == round(1 / 3, 3)   # c signed up 3 days ago: not old enough to count
    assert step(rep, "Asked")["users"] == 1 and step(rep, "Has a paid plan")["users"] == 1
    assert sum(s["count"] for s in rep["signups"]) == 4 and len(rep["signups"]) == 30
    q = next(f for f in rep["features"] if f["feature"] == "Question practice")
    assert q["users"] == 3 and q["events"] == 5
    assert rep["active"]["month"] >= 3


def test_a_trial_or_a_referral_is_not_counted_as_paid(client, db):
    now = utcnow() + timedelta(days=700)
    u = make_user(client, "FREE")
    row = db.get(User, u["id"])
    row.created_at = now - timedelta(days=5)
    sub = db.scalar(select(Subscription).where(Subscription.user_id == u["id"]))
    sub.plan, sub.source, sub.status, sub.expires_at = "PRO", "trial", "active", now + timedelta(days=5)
    db.commit()
    assert step(growth.report(db, 30, now=now), "Has a paid plan")["users"] == 0
    sub.source = "referral"
    db.commit()
    assert step(growth.report(db, 30, now=now), "Has a paid plan")["users"] == 0


def test_only_an_administrator_sees_the_numbers_and_they_hold_no_names(client, admin, student):
    assert client.get("/api/admin/growth", headers=student["headers"]).status_code == 403
    r = client.get("/api/admin/growth", headers=admin["headers"], params={"days": 30})
    assert r.status_code == 200 and {"funnel", "features", "active", "signups", "plans"} <= set(r.json())
    assert student["email"] not in r.text
    assert client.get("/api/admin/growth", headers=admin["headers"], params={"days": 3}).status_code == 422


def test_daily_answers_count_as_activity(client, db):
    now = utcnow() + timedelta(days=900)
    u = make_user(client, "FREE")
    row = db.get(User, u["id"])
    row.created_at = now - timedelta(days=4)
    qid = db.scalar(select(Question.id).where(Question.status == "approved"))
    db.add(DailyAnswer(user_id=u["id"], day=(now - timedelta(days=3)).date(), question_id=qid, selected_key="A", is_correct=True, created_at=now - timedelta(days=3)))
    db.commit()
    rep = growth.report(db, 30, now=now)
    assert step(rep, "Did something")["users"] == 1 and step(rep, "Came back")["users"] == 1
    assert any(f["feature"] == "Case of the day" for f in rep["features"])
