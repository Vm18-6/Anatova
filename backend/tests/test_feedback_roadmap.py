"""Feedback box (complaints, bugs, suggestions) and the public roadmap."""

from __future__ import annotations

import pytest

from app.core.config import settings
from app.core.ratelimit import limiter
from app.db import session as dbsession
from app.db.models import RoadmapItem, UserFeedback
from app.services import mailer, roadmap
from tests.conftest import PASSWORD, make_user
from tests.test_account_and_budget import leftovers


@pytest.fixture(autouse=True)
def fresh_limits():
    limiter.reset()
    yield


def send(client, user, message="The OSCE timer stops when I switch tabs.", kind="bug", page="/osce"):
    return client.post("/api/feedback", headers=user["headers"], json={"kind": kind, "message": message, "page": page})


def test_feedback_needs_a_signed_in_user_and_valid_text(client, student):
    assert client.post("/api/feedback", json={"kind": "bug", "message": "something is broken"}).status_code == 401
    assert send(client, student, message="no").status_code == 422  # too short to be a report
    assert send(client, student, kind="rant").status_code == 422
    assert send(client, student, message="x" * 2001).status_code == 422
    assert client.get("/api/feedback/mine").status_code == 401


def test_a_learner_sends_and_follows_their_own_messages_only(client, student):
    other = make_user(client)
    r = send(client, student)
    assert r.status_code == 201 and r.json()["status"] == "new" and r.json()["kind"] == "bug" and r.json()["page"] == "/osce"
    send(client, other, message="Please add more cardiology lessons.", kind="suggestion")
    mine = client.get("/api/feedback/mine", headers=student["headers"]).json()["items"]
    assert [m["message"] for m in mine] == ["The OSCE timer stops when I switch tabs."]
    assert mine[0]["admin_reply"] == "" and mine[0]["replied_at"] is None


def test_a_learner_cannot_flood_the_inbox(client, student):
    assert all(send(client, student, message=f"Message number {i} about the site").status_code == 201 for i in range(10))
    r = send(client, student, message="One message too many")
    assert r.status_code == 429 and r.headers["retry-after"] == "3600"


def test_the_administrator_is_told_by_e_mail_when_a_message_arrives(client, student, monkeypatch):
    sent: list[tuple] = []
    monkeypatch.setattr(settings, "SUPPORT_EMAIL", "owner@example.org")
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "brevo")
    monkeypatch.setattr(settings, "EMAIL_API_KEY", "k")
    monkeypatch.setattr(settings, "EMAIL_FROM", "no-reply@example.org")
    monkeypatch.setattr(mailer, "send", lambda to, subject, text, html: sent.append((to, subject, text, html)) or True)
    send(client, student, message="<b>The page</b> is blank & slow")
    assert len(sent) == 1 and sent[0][0] == "owner@example.org" and "bug" in sent[0][1]
    assert "The page" in sent[0][2] and "&lt;b&gt;" in sent[0][3]  # the learner's text cannot inject markup into the mail


def test_no_mail_is_attempted_without_a_support_address(client, student, monkeypatch):
    monkeypatch.setattr(settings, "SUPPORT_EMAIL", "")
    monkeypatch.setattr(mailer, "send", lambda *a, **k: pytest.fail("no address to notify"))
    assert send(client, student).status_code == 201


def test_admin_triage_status_reply_and_the_learner_sees_the_answer(client, student, admin):
    fid = send(client, student).json()["id"]
    assert client.get("/api/admin/feedback", headers=student["headers"]).status_code == 403
    lst = client.get("/api/admin/feedback", headers=admin["headers"], params={"status": "new"}).json()
    assert lst["total"] >= 1 and lst["counts"]["new"] >= 1 and any(i["id"] == fid and i["email"] for i in lst["items"])
    r = client.patch(f"/api/admin/feedback/{fid}", headers=admin["headers"], json={"status": "fixed", "admin_reply": "Fixed in today's update, thank you."})
    assert r.status_code == 200 and r.json()["status"] == "fixed" and r.json()["replied_at"]
    mine = client.get("/api/feedback/mine", headers=student["headers"]).json()["items"][0]
    assert mine["status"] == "fixed" and mine["admin_reply"].startswith("Fixed in today")
    assert client.patch(f"/api/admin/feedback/{fid}", headers=admin["headers"], json={"status": "weird"}).status_code == 422
    assert client.patch("/api/admin/feedback/nope", headers=admin["headers"], json={"status": "fixed"}).status_code == 404
    assert all(i["kind"] == "bug" for i in client.get("/api/admin/feedback", headers=admin["headers"], params={"kind": "bug"}).json()["items"])


def test_admin_can_delete_a_message(client, student, admin):
    fid = send(client, student).json()["id"]
    assert client.delete(f"/api/admin/feedback/{fid}", headers=admin["headers"]).status_code == 204
    assert client.get("/api/feedback/mine", headers=student["headers"]).json()["items"] == []


def test_deleting_an_account_deletes_its_messages_too(client):
    u = make_user(client)
    email = client.get("/api/auth/me", headers=u["headers"]).json()["email"]
    send(client, u)
    assert leftovers(u["id"], email).get("user_feedback") == 1
    assert client.post("/api/auth/delete-account", headers=u["headers"], json={"email": email, "password": PASSWORD}).status_code == 200
    assert leftovers(u["id"], email) == {}


# ------------------------------------------------------------------ roadmap


def test_the_roadmap_starts_with_what_is_done_and_what_is_planned(client, student):
    items = client.get("/api/roadmap", headers=student["headers"]).json()["items"]
    assert len(items) >= len(roadmap.DEFAULTS)
    statuses = [i["status"] for i in items]
    assert set(statuses) >= {"done", "planned"} and statuses == sorted(statuses, key=["in_progress", "planned", "done"].index)  # open work first
    assert client.get("/api/roadmap").status_code == 401


def test_seeding_never_overwrites_what_the_administrator_edited(client, admin):
    with dbsession.SessionLocal() as s:
        assert roadmap.ensure_defaults(s) == 0  # already there
        s.query(RoadmapItem).delete()
        s.commit()
        assert roadmap.ensure_defaults(s) == len(roadmap.DEFAULTS)


def test_admin_manages_roadmap_items(client, admin, student):
    h = admin["headers"]
    assert client.post("/api/admin/roadmap", headers=student["headers"], json={"title": "Hack", "status": "done"}).status_code == 403
    rid = client.post("/api/admin/roadmap", headers=h, json={"title": "Dark mode for lessons", "description": "Easier on the eyes.", "status": "in_progress", "kind": "feature"}).json()["id"]
    got = {i["id"]: i for i in client.get("/api/roadmap", headers=student["headers"]).json()["items"]}
    assert got[rid]["status"] == "in_progress" and got[rid]["done_at"] is None
    assert client.patch(f"/api/admin/roadmap/{rid}", headers=h, json={"status": "done"}).status_code == 200
    got = {i["id"]: i for i in client.get("/api/roadmap", headers=student["headers"]).json()["items"]}
    assert got[rid]["status"] == "done" and got[rid]["done_at"]
    assert client.patch(f"/api/admin/roadmap/{rid}", headers=h, json={"status": "planned"}).status_code == 200
    assert {i["id"]: i for i in client.get("/api/roadmap", headers=student["headers"]).json()["items"]}[rid]["done_at"] is None
    assert client.post("/api/admin/roadmap", headers=h, json={"title": "ab"}).status_code == 422
    assert client.delete(f"/api/admin/roadmap/{rid}", headers=h).status_code == 204
    assert rid not in {i["id"] for i in client.get("/api/roadmap", headers=student["headers"]).json()["items"]}


def test_the_roadmap_is_translated_but_what_learners_write_never_is(client, student, admin):
    send(client, student, message="Please add more lessons about the lungs.")
    tr = client.get("/api/roadmap", headers={**student["headers"], "X-Content-Language": "ru"})
    assert tr.status_code == 200 and {i["status"] for i in tr.json()["items"]} <= {"planned", "in_progress", "done"}
    mine = client.get("/api/feedback/mine", headers={**student["headers"], "X-Content-Language": "ru"}).json()["items"][0]
    assert mine["message"] == "Please add more lessons about the lungs."  # untouched
    with dbsession.SessionLocal() as s:
        assert s.query(UserFeedback).count() >= 1
