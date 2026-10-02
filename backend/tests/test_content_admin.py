"""Admin content tooling: Excel/CSV question import (dry run + real run), the template, AI question generation from a chosen
source, the curriculum (subjects/topics) editor endpoints and OSCE station management/generation."""

from __future__ import annotations

import csv
import io
import os

from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from app.db.models import AuditLog, OSCEStation, Question, Topic
from tests.conftest import make_user

HEADER = ["Question", "Option A", "Option B", "Option C", "Option D", "Option E", "Correct (A-E)", "Explanation", "Difficulty (1-5)", "Subject", "Topic", "Language (en/ar/ru/de)"]
EXPL = "Because this is the established first-line approach in current guidelines, while the other options are not indicated here."


def _stem(tag: str = "") -> str:
    return f"A {os.urandom(3).hex()} patient {tag} presents with a typical finding on examination. What is the most appropriate next step?"


def _xlsx(rows: list[list], header: list[str] = HEADER) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Questions"
    ws.append(header)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _upload(client, admin, content: bytes, *, name: str = "bank.xlsx", dry_run: bool = True, status: str = "approved"):
    return client.post("/api/admin/questions/import", headers=admin["headers"], files={"file": (name, io.BytesIO(content), "application/octet-stream")},
                       data={"dry_run": str(dry_run).lower(), "status": status})


# ============================================================================= import


def test_template_downloads_with_examples_subjects_and_instructions(client, admin):
    r = client.get("/api/admin/questions/import/template", headers=admin["headers"])
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/vnd.openxmlformats")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Questions", "Subjects", "Instructions"]
    assert [c.value for c in wb["Questions"][1]][:8] == HEADER[:8]
    assert wb["Subjects"].max_row > 1  # the seeded subjects are listed for the admin to copy from


def test_template_examples_are_themselves_importable(client, admin):
    """The two example rows must pass validation, so the template never teaches a format the importer refuses."""
    tpl = client.get("/api/admin/questions/import/template", headers=admin["headers"]).content
    body = _upload(client, admin, tpl, name="template.xlsx").json()
    assert body["ok"] and body["total"] == 2
    assert all(r["ok"] or any("Duplicate" in i for i in r["issues"]) for r in body["rows"]), body["rows"]


def test_dry_run_reports_every_row_and_writes_nothing(client, admin, db):
    good = [_stem("good"), "Option one", "Option two", "Option three", "Option four", "", "B", EXPL, 2, "cardiology", "", "en"]
    bad = ["Too short?", "x", "", "z", "", "", "Z", "short", 9, "no-such-subject", "", "xx"]
    body = _upload(client, admin, _xlsx([good, bad])).json()
    assert body["ok"] and body["total"] == 2 and body["valid"] == 1 and body["created"] == 0
    row2, row3 = body["rows"]
    assert row2["row"] == 2 and row2["ok"]
    assert row3["row"] == 3 and not row3["ok"]
    joined = " ".join(row3["issues"])
    for expected in ("no gaps", "Language must be", "Unknown subject", "too short"):
        assert expected in joined, joined
    assert db.scalar(select(Question).where(Question.stem == good[0])) is None


def test_real_import_creates_valid_rows_with_subject_new_topic_and_status(client, admin, db):
    topic = f"Imported topic {os.urandom(2).hex()}"
    rows = [
        [_stem("one"), "Alpha", "Beta", "Gamma", "Delta", "Epsilon", "E", EXPL, 4, "Cardiology", topic, ""],
        [_stem("two"), "Alpha", "Beta", "Gamma", "Delta", "", "1", EXPL, "", "cardiology", topic, "en"],
        ["مريض عمره 40 سنة عنده ألم مفاجئ في الصدر ممتد للظهر وفرق في ضغط الذراعين. ما التشخيص الأرجح " + os.urandom(2).hex(), "تسلخ الأبهر", "جلطة قلبية", "انسداد رئوي", "التهاب التامور", "", "أ",
         "ألم مفاجئ ممتد للظهر مع فرق في ضغط الذراعين يرجّح تسلخ الأبهر، بينما الاحتمالات الأخرى لا تفسّر هذا المزيج.", 3, "", "", ""],
    ]
    body = _upload(client, admin, _xlsx(rows), dry_run=False, status="pending_review").json()
    assert body["created"] == 3, body["rows"]
    db.expire_all()
    q1 = db.scalar(select(Question).where(Question.stem == rows[0][0]))
    q2 = db.scalar(select(Question).where(Question.stem == rows[1][0]))
    q3 = db.scalar(select(Question).where(Question.stem == rows[2][0]))
    assert q1.correct_key == "E" and len(q1.options) == 5 and q1.difficulty == 4 and q1.status == "pending_review" and q1.origin == "admin"
    assert q2.correct_key == "A" and len(q2.options) == 4 and q2.difficulty == 3  # "1" -> A, blank difficulty -> 3
    assert q1.topic_id and q1.topic_id == q2.topic_id  # one new topic, created once, shared by both rows
    assert db.get(Topic, q1.topic_id).name == topic
    assert q3.language == "ar" and q3.correct_key == "A"  # language detected from the text, Arabic letter accepted
    assert db.scalar(select(AuditLog).where(AuditLog.action == "admin.questions_imported").order_by(AuditLog.created_at.desc())) is not None


def test_duplicates_are_refused_against_the_bank_and_within_the_file(client, admin):
    stem = _stem("dup")
    row = [stem, "Alpha", "Beta", "Gamma", "Delta", "", "A", EXPL, 3, "", "", "en"]
    first = _upload(client, admin, _xlsx([row, row]), dry_run=False).json()
    assert first["created"] == 1 and "earlier row" in " ".join(first["rows"][1]["issues"])
    again = _upload(client, admin, _xlsx([row])).json()
    assert again["valid"] == 0 and "already in the bank" in " ".join(again["rows"][0]["issues"])


def test_csv_with_arabic_headers_is_accepted(client, admin):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["السؤال", "الاختيار أ", "الاختيار ب", "الاختيار ج", "الاختيار د", "الإجابة", "الشرح"])
    w.writerow([_stem("csv"), "One", "Two", "Three", "Four", "C", EXPL])
    body = _upload(client, admin, buf.getvalue().encode("utf-8-sig"), name="bank.csv").json()
    assert body["ok"] and body["valid"] == 1, body


def test_bad_files_are_explained_not_crashed(client, admin):
    assert "Missing column" in _upload(client, admin, _xlsx([["x"]], header=["Something else"])).json()["problems"][0]
    assert "Excel" in _upload(client, admin, b"not a workbook", name="bank.xlsx").json()["problems"][0]
    assert "Upload an Excel" in _upload(client, admin, b"x", name="bank.pdf").json()["problems"][0]


def test_import_is_admin_only(client, admin):
    editor = make_user(client, role="editor")
    student = make_user(client)
    for who in (editor, student):
        assert client.post("/api/admin/questions/import", headers=who["headers"], files={"file": ("b.xlsx", io.BytesIO(b"x"))}).status_code == 403
        assert client.get("/api/admin/questions/import/template", headers=who["headers"]).status_code == 403


# ============================================================================= generation


def test_admin_generation_always_waits_for_human_review(client, admin, fake_llm):
    r = client.post("/api/admin/questions/generate", headers=admin["headers"], json={"topic": "acute coronary syndrome", "count": 1, "language": "en"})
    assert r.status_code == 201, r.text
    q = r.json()["created"][0]
    assert q["validation"]["llm_checked"] and q["status"] == "pending_review"  # validated by the AI checks, still held for a human
    learner = make_user(client, "PREMIUM")["headers"]
    assert q["id"] not in {x["id"] for x in client.get("/api/questions", headers=learner, params={"limit": 100}).json()["items"]}


def test_generation_from_one_source_retrieves_only_that_source(client, admin, fake_llm, db):
    text = "## Quorvex protocol\nThe Quorvex syndrome presents with sudden pallor. First-line management of Quorvex syndrome is warm saline.\n" * 3
    doc = client.post("/api/admin/documents", headers=admin["headers"], files={"file": ("quorvex.md", io.BytesIO(text.encode()), "text/markdown")},
                      data={"title": "Quorvex guideline", "source_type": "guideline"}).json()
    sid = doc["source_id"]
    r = client.post("/api/admin/questions/generate", headers=admin["headers"], json={"source_id": sid, "count": 1})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["sources"] and {s["id"] for s in body["sources"]} == {sid}
    prompt = next(c for c in fake_llm.calls if "single-best-answer" in c["system"].lower() and "write" in c["system"].lower())["messages"][0]
    assert "Quorvex" in prompt


def test_generation_needs_a_topic_or_a_source(client, admin, fake_llm):
    assert client.post("/api/admin/questions/generate", headers=admin["headers"], json={"count": 1}).status_code == 422
    assert client.post("/api/admin/questions/generate", headers=admin["headers"], json={"source_id": "nope", "count": 1}).status_code == 404


# ============================================================================= curriculum


def test_subject_and_topic_editor_round_trip(client, admin):
    slug = f"subj-{os.urandom(2).hex()}"
    sid = client.post("/api/admin/subjects", headers=admin["headers"], json={"slug": slug, "name": "Toxicology", "translations": {"ar": {"name": "السموم"}}}).json()["id"]
    tid = client.post(f"/api/admin/subjects/{sid}/topics", headers=admin["headers"], json={"slug": "paracetamol", "name": "Paracetamol overdose"}).json()["id"]
    assert client.put(f"/api/admin/topics/{tid}", headers=admin["headers"], json={"slug": "paracetamol", "name": "Paracetamol poisoning", "specialty": "Emergency"}).status_code == 200
    item = next(s for s in client.get("/api/admin/subjects", headers=admin["headers"]).json()["items"] if s["id"] == sid)
    assert item["translations"]["ar"]["name"] == "السموم" and item["topics"][0]["name"] == "Paracetamol poisoning" and item["topics"][0]["question_count"] == 0
    assert client.delete(f"/api/admin/topics/{tid}", headers=admin["headers"]).status_code == 204
    assert client.delete(f"/api/admin/subjects/{sid}", headers=admin["headers"]).status_code == 204
    assert sid not in {s["id"] for s in client.get("/api/admin/subjects", headers=admin["headers"]).json()["items"]}


# ============================================================================= OSCE


def test_osce_detail_edit_and_status(client, admin, db):
    sid = db.scalar(select(OSCEStation.id).limit(1))
    full = client.get(f"/api/admin/osce/{sid}", headers=admin["headers"]).json()
    assert full["patient_state"]["facts"] and full["checklist"]  # the hidden state is visible to the admin editor only
    body = {k: full[k] for k in ("title", "station_type", "specialty", "difficulty", "duration_min", "language", "candidate_instructions", "checklist", "patient_state", "common_mistakes", "model_approach", "status")}
    body["duration_min"] = 9
    assert client.put(f"/api/admin/osce/{sid}", headers=admin["headers"], json=body).status_code == 200
    broken = {**body, "checklist": [{"id": "c1", "text": "x", "topic": "no-such-fact"}]}
    assert client.put(f"/api/admin/osce/{sid}", headers=admin["headers"], json=broken).status_code == 422
    assert client.post(f"/api/admin/osce/{sid}/status", headers=admin["headers"], json={"status": "approved"}).json()["status"] == "approved"
    assert client.get(f"/api/admin/osce/{sid}", headers=admin["headers"]).json()["duration_min"] == 9


def test_ai_osce_station_is_a_reviewed_draft(client, admin, fake_llm):
    r = client.post("/api/admin/osce/generate", headers=admin["headers"], json={"topic": "headache", "station_type": "history", "language": "en"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "pending_review" and body["schema_issues"] == []
    learner = make_user(client, "PREMIUM")["headers"]
    assert body["id"] not in {s["id"] for s in client.get("/api/osce/stations", headers=learner).json()["items"]}
