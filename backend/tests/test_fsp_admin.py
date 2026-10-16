"""An administrator can add, edit, hide and mark as reviewed the German conversation stations."""

from __future__ import annotations

import copy

import pytest
from sqlalchemy import delete

from app.db.models import FspAttempt, FspStation
from app.seed.fsp import STATIONS
from app.services import fsp as svc

NEW_ID = "test-anamnese-kopfschmerz"


@pytest.fixture(autouse=True)
def _cleanup(db):
    yield
    db.execute(delete(FspAttempt).where(FspAttempt.station_id == NEW_ID))
    db.execute(delete(FspStation).where(FspStation.id == NEW_ID))
    db.commit()


def seed_copy(title_de="Anamnese: Kopfschmerzen"):
    data = copy.deepcopy({k: v for k, v in next(s for s in STATIONS if s["id"] == "anamnese-brustschmerz").items() if k != "id"})
    data["title"]["de"] = title_de
    data["free"] = False
    return data


def put(client, admin, sid, data, **extra):
    return client.put(f"/api/admin/fsp/stations/{sid}", headers=admin["headers"], json={"data": data, **extra})


def test_the_shipped_stations_pass_the_validation_the_admin_tool_uses():
    for st in STATIONS:
        assert svc.validate_station({k: v for k, v in st.items() if k != "id"}) == [], st["id"]


def test_only_an_administrator_can_use_the_tools(client, student, premium, admin):
    for h in (student["headers"], premium["headers"]):
        assert client.get("/api/admin/fsp/stations", headers=h).status_code == 403
        assert client.put(f"/api/admin/fsp/stations/{NEW_ID}", headers=h, json={"data": seed_copy()}).status_code == 403
        assert client.post("/api/admin/fsp/validate", headers=h, json={"data": {}}).status_code == 403
    assert client.get("/api/admin/fsp/stations", headers=admin["headers"]).status_code == 200


def test_the_list_shows_the_shipped_stations_as_drafts(client, admin):
    items = {s["id"]: s for s in client.get("/api/admin/fsp/stations", headers=admin["headers"]).json()["items"]}
    assert {"anamnese-brustschmerz", "anamnese-bauchschmerz", "arzt-arzt-pneumonie"} <= set(items)
    first = items["anamnese-brustschmerz"]
    assert first["published"] is True and first["review"]["status"] == "draft" and first["origin"] == "seed" and first["steps"] == 9
    full = client.get("/api/admin/fsp/stations/anamnese-brustschmerz", headers=admin["headers"]).json()
    assert full["data"]["steps"][0]["options"][0]["score"] in (0, 1, 2)  # the administrator sees the scores and the reasons
    assert client.get("/api/admin/fsp/stations/nope", headers=admin["headers"]).status_code == 404


def test_a_new_station_is_validated_saved_and_playable(client, admin, premium, db):
    bad = seed_copy()
    bad["steps"][0]["options"][1]["score"] = 2  # two best sentences
    bad["steps"][1]["options"][0]["why"] = {"en": "", "ar": ""} if bad["steps"][1]["options"][0]["score"] < 2 else bad["steps"][1]["options"][0].get("why")
    r = put(client, admin, NEW_ID, bad)
    assert r.status_code == 422 and any("exactly one option with score 2" in i for i in r.json()["detail"]["issues"])
    assert put(client, admin, "Bad Id!", seed_copy()).status_code == 422
    assert client.post("/api/admin/fsp/validate", headers=admin["headers"], json={"data": {"kind": "x"}}).json()["issues"]
    assert client.post("/api/admin/fsp/validate", headers=admin["headers"], json={"data": seed_copy()}).json()["issues"] == []

    ok = put(client, admin, NEW_ID, seed_copy())
    assert ok.status_code == 200 and ok.json()["origin"] == "admin" and ok.json()["review"]["status"] == "draft"
    listing = client.get("/api/fsp/stations", headers=premium["headers"]).json()["items"]
    mine = next(s for s in listing if s["id"] == NEW_ID)
    assert mine["title"]["de"] == "Anamnese: Kopfschmerzen" and mine["locked"] is False
    started = client.post(f"/api/fsp/stations/{NEW_ID}/start", headers=premium["headers"])
    assert started.status_code == 201 and len(started.json()["station"]["steps"]) == 9


def test_hiding_a_station_removes_it_for_learners_but_not_for_the_administrator(client, admin, premium):
    put(client, admin, NEW_ID, seed_copy())
    assert put(client, admin, NEW_ID, seed_copy(), published=False).status_code == 200
    assert NEW_ID not in [s["id"] for s in client.get("/api/fsp/stations", headers=premium["headers"]).json()["items"]]
    assert client.post(f"/api/fsp/stations/{NEW_ID}/start", headers=premium["headers"]).status_code == 404
    assert client.post(f"/api/fsp/stations/{NEW_ID}/start", headers=admin["headers"]).status_code == 201  # the administrator can try it
    assert NEW_ID in [s["id"] for s in client.get("/api/admin/fsp/stations", headers=admin["headers"]).json()["items"]]


def test_an_edit_makes_the_station_a_draft_again_and_review_needs_a_name(client, admin, premium):
    put(client, admin, NEW_ID, seed_copy())
    assert put(client, admin, NEW_ID, seed_copy(), review={"status": "reviewed", "by": ""}).status_code == 422
    done = put(client, admin, NEW_ID, seed_copy(), review={"status": "reviewed", "by": "Dr Weber, Innere Medizin", "note": "all sentences read"})
    assert done.json()["review"]["status"] == "reviewed" and done.json()["review"]["on"]
    shown = next(s for s in client.get("/api/fsp/stations", headers=premium["headers"]).json()["items"] if s["id"] == NEW_ID)
    assert shown["review"]["status"] == "reviewed" and shown["review"]["by"].startswith("Dr Weber")
    same = put(client, admin, NEW_ID, seed_copy())  # saved again without a change: the review stays
    assert same.json()["review"]["status"] == "reviewed"
    edited = put(client, admin, NEW_ID, seed_copy("Anamnese: Kopfschmerzen (neu)"))
    assert edited.json()["review"]["status"] == "draft"


def test_an_edited_station_is_what_the_learner_plays(client, admin, premium):
    put(client, admin, NEW_ID, seed_copy())
    data = seed_copy("Anamnese: geändert")
    data["steps"][0]["other"]["de"] = "Guten Tag. Mein Kopf tut seit gestern sehr weh."
    put(client, admin, NEW_ID, data)
    body = client.post(f"/api/fsp/stations/{NEW_ID}/start", headers=premium["headers"]).json()["station"]
    assert body["title"]["de"] == "Anamnese: geändert" and body["steps"][0]["other"]["de"].startswith("Guten Tag. Mein Kopf")


def test_an_administrator_edit_of_a_shipped_station_is_not_overwritten(client, admin, premium, db):
    """The shipped text is copied only when the station is missing: a later start of the app must not undo an edit."""
    row = db.get(FspStation, "anamnese-bauchschmerz")
    original = copy.deepcopy(row.data)
    try:
        data = copy.deepcopy(original)
        data["minutes"] = 12
        assert put(client, admin, "anamnese-bauchschmerz", data).status_code == 200
        svc.ensure_seeded(db)
        db.expire_all()
        assert db.get(FspStation, "anamnese-bauchschmerz").data["minutes"] == 12
    finally:
        row = db.get(FspStation, "anamnese-bauchschmerz")
        row.data, row.review = original, {"status": "draft", "by": "", "note": "", "on": ""}
        db.commit()


def test_a_physician_editor_can_edit_and_review_the_stations_but_nothing_else_of_the_console(client, admin, premium, db):
    from tests.conftest import make_user

    editor = make_user(client, "FREE", role="editor")
    assert client.get("/api/admin/fsp/stations", headers=editor["headers"]).status_code == 200
    assert client.get("/api/admin/users", headers=editor["headers"]).status_code == 403  # the rest of the console stays closed
    assert put_as(client, editor, NEW_ID, seed_copy()).status_code == 200
    done = put_as(client, editor, NEW_ID, seed_copy(), review={"status": "reviewed", "by": "Dr Weber, Innere Medizin"})
    assert done.status_code == 200 and done.json()["review"]["status"] == "reviewed"
    row = db.get(FspStation, NEW_ID)
    db.refresh(row)
    assert row.review["by_user"] == editor["id"]  # who did it is recorded, not only the name that was typed
    shown = next(s for s in client.get("/api/fsp/stations", headers=premium["headers"]).json()["items"] if s["id"] == NEW_ID)
    assert shown["review"]["by"].startswith("Dr Weber")


def put_as(client, user, sid, data, **extra):
    return client.put(f"/api/admin/fsp/stations/{sid}", headers=user["headers"], json={"data": data, **extra})
