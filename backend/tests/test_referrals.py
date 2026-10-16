"""Invite a friend: a week of PRO for both once the friend has really started."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.security import utcnow
from app.db.models import Question, QuestionAttempt, Referral, ReferralCode, Subscription, User
from app.services import referrals as svc
from tests.conftest import make_user


@pytest.fixture(autouse=True)
def _clean(db):
    yield
    db.execute(delete(Referral))
    db.execute(delete(ReferralCode))
    db.commit()


def answer_n(db, user, n):
    qid = db.scalar(select(Question.id).where(Question.status == "approved"))
    for _ in range(n):
        db.add(QuestionAttempt(user_id=user["id"], question_id=qid, selected_key="A", is_correct=True, mode="practice"))
    db.commit()


def sub(db, user):
    db.expire_all()
    return db.scalar(select(Subscription).where(Subscription.user_id == user["id"]))


def test_everyone_has_a_code_and_a_link(client, student):
    a = client.get("/api/referrals", headers=student["headers"]).json()
    assert len(a["code"]) == 6 and a["path"] == f"/register?ref={a['code']}" and a["invited"] == 0 and a["days_earned"] == 0
    assert client.get("/api/referrals", headers=student["headers"]).json()["code"] == a["code"]  # stable


def test_both_get_a_week_of_pro_once_the_friend_has_answered_enough(client, student, db):
    friend = make_user(client, "FREE")
    code = client.get("/api/referrals", headers=student["headers"]).json()["code"]
    assert client.post("/api/referrals/claim", headers=friend["headers"], json={"code": code.lower()}).json() == {"result": "ok"}
    assert client.get("/api/referrals", headers=student["headers"]).json()["rewarded"] == 0  # nothing yet
    st = client.get("/api/referrals", headers=friend["headers"]).json()["my_status"]
    assert st["status"] == "pending" and st["needed"] == 10 and st["answered"] == 0
    answer_n(db, friend, 9)
    assert client.get("/api/referrals", headers=friend["headers"]).json()["my_status"]["status"] == "pending"
    answer_n(db, friend, 1)
    before = utcnow()
    mine = client.get("/api/referrals", headers=student["headers"]).json()
    assert mine["rewarded"] == 1 and mine["days_earned"] == 7
    for u in (student, friend):
        s = sub(db, u)
        assert s.plan == "PRO" and s.source == "referral" and before + timedelta(days=6) < s.expires_at < before + timedelta(days=8)
        assert client.get("/api/notebook", headers=u["headers"]).status_code == 200  # PRO features work
    assert client.get("/api/referrals", headers=friend["headers"]).json()["my_status"]["status"] == "rewarded"
    client.get("/api/referrals", headers=student["headers"])  # asking again does not reward twice
    assert round((sub(db, student).expires_at - before).total_seconds() / 86400) == 7


def test_someone_who_already_has_access_gets_more_days_not_a_downgrade(client, student, db):
    friend = make_user(client, "PREMIUM")
    row = sub(db, friend)
    row.expires_at, row.source = utcnow() + timedelta(days=20), "admin"
    db.commit()
    end = row.expires_at
    code = client.get("/api/referrals", headers=student["headers"]).json()["code"]
    client.post("/api/referrals/claim", headers=friend["headers"], json={"code": code})
    answer_n(db, friend, 10)
    client.get("/api/referrals", headers=friend["headers"])
    s = sub(db, friend)
    assert s.plan == "PREMIUM" and s.source == "admin" and s.expires_at == end + timedelta(days=7)


def test_claims_are_checked(client, student, db):
    code = client.get("/api/referrals", headers=student["headers"]).json()["code"]
    assert client.post("/api/referrals/claim", headers=student["headers"], json={"code": code}).json() == {"result": "own"}
    assert client.post("/api/referrals/claim", headers=student["headers"], json={"code": "ZZZZZZ"}).status_code == 404
    friend = make_user(client, "FREE")
    assert client.post("/api/referrals/claim", headers=friend["headers"], json={"code": code}).json() == {"result": "ok"}
    assert client.post("/api/referrals/claim", headers=friend["headers"], json={"code": code}).json() == {"result": "already"}
    old = make_user(client, "FREE")
    db.get(User, old["id"]).created_at = utcnow() - timedelta(days=10)
    db.commit()
    assert client.post("/api/referrals/claim", headers=old["headers"], json={"code": code}).json() == {"result": "too_old"}  # an old account cannot be invited


def test_an_unconfirmed_address_blocks_the_reward_when_the_platform_asks_for_confirmation(client, student, db, monkeypatch):
    friend = make_user(client, "FREE")
    db.get(User, friend["id"]).email_verified = False
    db.commit()
    code = svc.code_for(db, db.get(User, student["id"]))
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    svc.claim(db, db.get(User, friend["id"]), code)
    answer_n(db, friend, 12)
    assert svc.evaluate(db, db.get(User, student["id"])) == 0
    db.get(User, friend["id"]).email_verified = True
    db.commit()
    assert svc.evaluate(db, db.get(User, student["id"])) == 1


def test_an_inviter_is_rewarded_for_a_limited_number_of_friends(client, student, db, monkeypatch):
    monkeypatch.setattr(svc, "MAX_REWARDS", 2)
    code = client.get("/api/referrals", headers=student["headers"]).json()["code"]
    for _ in range(3):
        f = make_user(client, "FREE")
        svc.claim(db, db.get(User, f["id"]), code)
        answer_n(db, f, 10)
        client.get("/api/referrals", headers=f["headers"])
        assert sub(db, f).plan == "PRO"  # every friend gets the week
    info = client.get("/api/referrals", headers=student["headers"]).json()
    assert info["rewarded"] == 3 and info["days_earned"] == 14 and info["cap_reached"] is True
    end = sub(db, student).expires_at
    assert end < utcnow() + timedelta(days=15)  # two weeks for the inviter, not three
