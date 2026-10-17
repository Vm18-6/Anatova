"""An administrator adds, changes, hides and deletes lessons, glossary terms, conversation stations and exams."""

from __future__ import annotations

import copy

import pytest
from sqlalchemy import delete

from app.db.models import AppSetting, Exam, FspStation, GlossaryTerm, Lesson
from app.services import glossary, lessons


@pytest.fixture(autouse=True)
def _clean(db):
    yield
    db.rollback()
    db.execute(delete(Lesson))
    db.execute(delete(GlossaryTerm))
    db.execute(delete(AppSetting).where(AppSetting.key.like("deleted.%")))
    db.execute(delete(FspStation).where(FspStation.id == "anamnese-test-loeschen"))
    db.commit()


def a_lesson(slug="heart-failure-basics"):
    d = copy.deepcopy(lessons.load_all()["nste-acs"])
    d["slug"] = slug
    d["title"] = "Heart failure basics"
    return d


def term(slug="angina"):
    return {"slug": slug, "en": "Angina", "ar": "الذبحة الصدرية", "de": "Angina pectoris", "ru": "стенокардия",
            "def": {"en": "Chest pain from too little blood to the heart muscle.", "ar": "ألم في الصدر لنقص الدم عن عضلة القلب."}}


# ------------------------------------------------------------------ lessons


def test_only_an_administrator_manages_content(client, student, admin):
    for url in ("/api/admin/lessons", "/api/admin/glossary"):
        assert client.get(url, headers=student["headers"]).status_code == 403
        assert client.get(url, headers=admin["headers"]).status_code == 200


def test_the_shipped_lesson_is_listed_and_a_new_one_can_be_added_and_published(client, admin, student):
    h = admin["headers"]
    items = {i["slug"]: i for i in client.get("/api/admin/lessons", headers=h).json()["items"]}
    assert items["nste-acs"]["origin"] == "seed" and items["nste-acs"]["published"] is False and items["nste-acs"]["problems"] == 0
    r = client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": a_lesson(), "published": True})
    assert r.status_code == 200 and r.json()["created"] is True
    seen = client.get("/api/lessons", headers=student["headers"]).json()["items"]
    assert [i["slug"] for i in seen] == ["heart-failure-basics"]
    got = client.get("/api/lessons/heart-failure-basics", headers=student["headers"]).json()
    assert got["title"] == "Heart failure basics" and "correct" not in str(got["steps"][0]["checks"])
    assert client.post("/api/lessons/heart-failure-basics/check", headers=student["headers"], json={"check_id": "q1", "choice": "A"}).json()["correct"] is True
    assert client.get("/api/admin/lessons/heart-failure-basics", headers=h).json()["origin"] == "admin"


def test_a_lesson_whose_numbers_are_not_in_its_quote_cannot_be_published_but_can_be_a_draft(client, admin, student):
    h = admin["headers"]
    d = a_lesson()
    d["claims"]["ticagrelor"]["text"] = d["claims"]["ticagrelor"]["text"] + " 999"
    r = client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": True})
    assert r.status_code == 422 and any("999" in p for p in r.json()["detail"]["problems"])
    assert client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": False}).status_code == 200
    assert client.get("/api/lessons", headers=student["headers"]).json() == {"items": []}  # a draft is not shown to learners


def test_a_lesson_with_a_broken_structure_is_refused_with_sentences(client, admin):
    h = admin["headers"]
    assert client.put("/api/admin/lessons/Bad_Id", headers=h, json={"data": a_lesson(), "published": False}).status_code == 422
    d = a_lesson()
    d["slug"] = "other-slug"
    assert "slug must be" in str(client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": False}).json())
    d = a_lesson()
    del d["steps"]
    assert client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": False}).status_code == 422
    d = a_lesson()
    d["steps"][0]["figure"] = {"image_url": "https://evil.example/x.png"}
    r = client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": True})
    assert r.status_code == 422 and any("images must come from" in p for p in r.json()["detail"]["problems"])


def test_a_lesson_can_be_edited_and_deleted_and_a_deleted_shipped_one_stays_deleted(client, admin, student, db):
    h = admin["headers"]
    d = a_lesson()
    client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": True})
    d["title"] = "Heart failure, revised"
    r = client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": True})
    assert r.json()["created"] is False
    assert client.get("/api/lessons/heart-failure-basics", headers=student["headers"]).json()["title"] == "Heart failure, revised"
    assert client.delete("/api/admin/lessons/heart-failure-basics", headers=h).status_code == 204
    assert client.get("/api/lessons/heart-failure-basics", headers=student["headers"]).status_code == 404
    assert client.delete("/api/admin/lessons/heart-failure-basics", headers=h).status_code == 404
    # a shipped lesson: deleted for good, even after the next start copies the shipped ones in again
    assert client.delete("/api/admin/lessons/nste-acs", headers=h).status_code == 204
    lessons.ensure_seeded(db)
    assert db.get(Lesson, "nste-acs") is None
    assert "nste-acs" not in [i["slug"] for i in client.get("/api/admin/lessons", headers=h).json()["items"]]
    # creating it again with the same id brings it back
    assert client.put("/api/admin/lessons/nste-acs", headers=h, json={"data": lessons.load_all()["nste-acs"], "published": False}).status_code == 200
    assert "nste-acs" in [i["slug"] for i in client.get("/api/admin/lessons", headers=h).json()["items"]]


# ------------------------------------------------------------------ glossary


def test_a_glossary_term_can_be_added_and_shows_on_the_public_pages(client, admin):
    h = admin["headers"]
    assert client.put("/api/admin/glossary/angina", headers=h, json={"data": term(), "published": True}).json()["created"] is True
    assert "Angina" in client.get("/glossary").text and "стенокардия" in client.get("/glossary", params={"q": "стенок"}).text
    page = client.get("/glossary/angina")
    assert page.status_code == 200 and "Angina pectoris" in page.text
    sm = client.get("/sitemap.xml")
    if sm.status_code == 200:  # the sitemap exists once the web app is built
        assert "/glossary/angina" in sm.text


def test_a_hidden_or_deleted_term_disappears_from_the_public_pages(client, admin, db):
    h = admin["headers"]
    client.put("/api/admin/glossary/angina", headers=h, json={"data": term(), "published": True})
    client.put("/api/admin/glossary/angina", headers=h, json={"data": term(), "published": False})
    assert client.get("/glossary/angina").status_code == 404
    assert "Angina pectoris" not in client.get("/glossary").text
    client.put("/api/admin/glossary/angina", headers=h, json={"data": term(), "published": True})
    assert client.delete("/api/admin/glossary/angina", headers=h).status_code == 204
    assert client.get("/glossary/angina").status_code == 404
    assert client.delete("/api/admin/glossary/stroke", headers=h).status_code == 204  # a shipped term
    assert client.get("/glossary/stroke").status_code == 404
    glossary.ensure_seeded(db)
    assert client.get("/glossary/stroke").status_code == 404  # and it stays deleted
    assert client.get("/glossary/myocardial-infarction").status_code == 200


def test_a_glossary_term_needs_all_four_languages_and_a_definition(client, admin):
    h = admin["headers"]
    bad = term()
    del bad["ru"]
    r = client.put("/api/admin/glossary/angina", headers=h, json={"data": bad, "published": True})
    assert r.status_code == 422 and any("ru" in p for p in r.json()["detail"]["problems"])
    bad = term()
    bad["def"]["en"] = ""
    assert client.put("/api/admin/glossary/angina", headers=h, json={"data": bad, "published": True}).status_code == 422
    assert client.put("/api/admin/glossary/A", headers=h, json={"data": term("A"), "published": True}).status_code == 422


def test_injected_markup_in_a_term_is_escaped_on_the_public_page(client, admin):
    h = admin["headers"]
    t = term()
    t["en"] = "<script>alert(1)</script>"
    client.put("/api/admin/glossary/angina", headers=h, json={"data": t, "published": True})
    assert "<script>alert(1)</script>" not in client.get("/glossary/angina").text and "<script>alert(1)</script>" not in client.get("/glossary").text


# ------------------------------------------------------------------ stations and exams


def test_an_administrator_can_delete_a_station(client, admin, db):
    h = admin["headers"]
    data = copy.deepcopy(client.get("/api/admin/fsp/stations/anamnese-bauchschmerz", headers=h).json()["data"])
    data["id"] = "anamnese-test-loeschen"
    assert client.put("/api/admin/fsp/stations/anamnese-test-loeschen", headers=h, json={"data": data, "published": False}).status_code == 200
    assert client.delete("/api/admin/fsp/stations/anamnese-test-loeschen", headers=h).status_code == 204
    assert db.get(FspStation, "anamnese-test-loeschen") is None
    assert client.delete("/api/admin/fsp/stations/anamnese-test-loeschen", headers=h).status_code == 404


def test_a_shipped_station_that_is_deleted_does_not_come_back(client, admin, db):
    from app.services import fsp

    h = admin["headers"]
    assert client.delete("/api/admin/fsp/stations/anamnese-bauchschmerz", headers=h).status_code == 204
    fsp.ensure_seeded(db)
    assert db.get(FspStation, "anamnese-bauchschmerz") is None
    db.execute(delete(AppSetting).where(AppSetting.key == "deleted.fsp"))
    db.commit()
    fsp.ensure_seeded(db)  # forgetting the deletion restores the shipped station, so the shared test data is whole again
    assert db.get(FspStation, "anamnese-bauchschmerz") is not None


def test_an_exam_can_be_deleted(client, admin, db):
    h = admin["headers"]
    r = client.post("/api/admin/exams", headers=h, json={"code": "test-del", "name": "To delete"})
    assert r.status_code in (200, 201), r.text
    eid = r.json()["id"]
    assert client.delete(f"/api/admin/exams/{eid}", headers=h).status_code == 204
    assert db.get(Exam, eid) is None
    assert client.delete(f"/api/admin/exams/{eid}", headers=h).status_code == 404


# ------------------------------------------------------------------ community


def test_an_administrator_can_remove_a_group_and_a_leaderboard_entry(client, admin, pro, db):
    from app.db.models import ChallengeEntry
    from app.api.challenge import week_key

    h = admin["headers"]
    g = client.post("/api/groups", headers=pro["headers"], json={"name": "Cairo year 5"})
    assert g.status_code in (200, 201), g.text
    gid = g.json()["id"]
    items = client.get("/api/admin/community/groups", headers=h).json()["items"]
    assert any(i["id"] == gid and i["members"] == 1 for i in items)
    assert client.get("/api/admin/community/groups", headers=pro["headers"]).status_code == 403
    assert client.delete(f"/api/admin/community/groups/{gid}", headers=h).status_code == 204
    assert client.delete(f"/api/admin/community/groups/{gid}", headers=h).status_code == 404
    e = ChallengeEntry(week_key=week_key(), user_id=pro["id"], nickname="rude", correct=3, total=5, time_s=40)
    db.add(e)
    db.commit()
    eid = e.id
    listed = client.get("/api/admin/community/challenge", headers=h).json()["items"]
    assert any(i["id"] == eid and i["nickname"] == "rude" for i in listed)
    assert client.delete(f"/api/admin/community/challenge/{eid}", headers=h).status_code == 204
    db.expire_all()
    assert db.get(ChallengeEntry, eid) is None


def test_an_administrator_can_list_edit_and_delete_any_drug_whatever_its_status(client, admin, db):
    from app.db.models import Drug

    h = admin["headers"]
    r = client.post("/api/admin/drugs", headers=h, json={"generic_name": "zzdraftdrug", "drug_class": "test", "status": "draft"})
    assert r.status_code == 201
    did = r.json()["id"]
    listed = client.get("/api/admin/drugs", headers=h, params={"q": "zzdraft"}).json()["items"]
    assert [i["id"] for i in listed] == [did] and listed[0]["status"] == "draft"
    raw = client.get(f"/api/admin/drugs/{did}", headers=h).json()["data"]
    assert raw["generic_name"] == "zzdraftdrug" and raw["references"] == [] and raw["status"] == "draft"
    raw["drug_class"] = "changed"
    assert client.put(f"/api/admin/drugs/{did}", headers=h, json=raw).status_code == 200
    assert client.get(f"/api/admin/drugs/{did}", headers=h).json()["data"]["drug_class"] == "changed"
    assert client.get("/api/admin/drugs", headers=admin["headers"]).status_code == 200
    assert client.delete(f"/api/admin/drugs/{did}", headers=h).status_code == 204
    db.expire_all()
    assert db.get(Drug, did) is None
    assert client.get(f"/api/admin/drugs/{did}", headers=h).status_code == 404


# ------------------------------------------------------------------ links that run code


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "data:text/html,<script>1</script>", "vbscript:x", "//evil.example/x", "https://a.example/x y"])
def test_a_link_that_is_not_a_plain_web_address_is_refused_everywhere(client, admin, bad):
    h = admin["headers"]
    d = a_lesson()
    d["source"]["url"] = bad
    r = client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": True})
    assert r.status_code == 422 and any("source.url" in p for p in r.json()["detail"]["problems"])
    assert client.post("/api/admin/sources", headers=h, json={"title": "A source title", "url": bad}).status_code == 422
    q = {"stem": "Which drug is first line for anaphylaxis?", "options": [{"key": k, "text": t} for k, t in zip("ABCD", ("Adrenaline", "Aspirin", "Atropine", "Amoxicillin"))],
         "correct_key": "A", "explanation": "Intramuscular adrenaline is first line.", "references": [{"title": "Guideline", "url": bad}]}
    assert client.post("/api/admin/questions", headers=h, json=q).status_code == 422
    files = {"file": ("note.txt", b"A short educational note about adrenaline in anaphylaxis, long enough to be read.", "text/plain")}
    assert client.post("/api/admin/documents", headers=h, files=files, data={"title": "Note", "url": bad}).status_code == 422


def test_ordinary_https_addresses_are_still_accepted(client, admin):
    h = admin["headers"]
    d = a_lesson()
    d["source"]["url"] = "https://cr.minzdrav.gov.ru/recomend/1"
    assert client.put("/api/admin/lessons/heart-failure-basics", headers=h, json={"data": d, "published": True}).status_code == 200


# ------------------------------------------------------------------ the first visitors


def test_two_requests_that_copy_the_shipped_content_at_once_do_not_fail(db):
    """Found by the load test: the first visitors of a fresh database all copy the shipped terms together; the loser of the race must not get an error."""
    from sqlalchemy.orm import Session

    from app.db.session import SessionLocal

    db.execute(delete(GlossaryTerm))
    db.commit()
    a, b = SessionLocal(), SessionLocal()
    try:
        for s in (a, b):  # both see an empty table, as two simultaneous requests do
            assert not list(s.query(GlossaryTerm.slug).limit(1))
        glossary.ensure_seeded(a)
        # b already decided that nothing is there: it inserts the same keys, and must survive the clash
        from app.seed.terms import TERMS
        for n, t in enumerate(TERMS):
            b.add(GlossaryTerm(slug=t["slug"], data=t, published=True, origin="seed", sort_order=n))
        from app.services import tombstones

        tombstones.commit_seed(b)
        assert isinstance(b, Session) and b.query(GlossaryTerm).count() == len(TERMS)
    finally:
        a.close()
        b.close()
