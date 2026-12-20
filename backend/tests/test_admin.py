from __future__ import annotations

import io
import json

from sqlalchemy import select

from app.db.models import AuditLog, Document, MedicalSource, Question
from app.rag.retrieval import hybrid_search
from tests.conftest import make_user

QUESTION = {
    "stem": "A 70-year-old woman presents with sudden painless loss of vision in one eye. Fundoscopy shows a cherry-red spot at the macula. What is the diagnosis?",
    "options": [{"key": k, "text": t} for k, t in zip("ABCDE", ["Central retinal artery occlusion", "Central retinal vein occlusion", "Retinal detachment", "Vitreous haemorrhage", "Acute angle-closure glaucoma"])],
    "correct_key": "A", "explanation": "A cherry-red spot with sudden painless monocular vision loss indicates central retinal artery occlusion, an ophthalmic emergency.", "difficulty": 3, "exam_codes": ["medical-school"],
}


def test_admin_user_management_and_audit(client, admin, student, db):
    users = client.get("/api/admin/users", headers=admin["headers"], params={"q": student["email"][:8]}).json()
    assert users["total"] >= 1
    detail = client.get(f"/api/admin/users/{student['id']}", headers=admin["headers"]).json()
    assert detail["subscription"]["plan"] == "FREE" and "password_hash" not in json.dumps(detail)
    assert client.patch(f"/api/admin/users/{student['id']}", headers=admin["headers"], json={"role": "editor"}).status_code == 200
    assert client.patch(f"/api/admin/users/{student['id']}", headers=admin["headers"], json={"role": "superuser"}).status_code == 422
    assert client.patch(f"/api/admin/users/{student['id']}", headers=admin["headers"], json={"password_hash": "x"}).status_code == 422  # extra fields forbidden
    assert client.put(f"/api/admin/users/{student['id']}/subscription", headers=admin["headers"], json={"plan": "PRO"}).json()["plan"] == "PRO"
    actions = {a.action for a in db.scalars(select(AuditLog))}
    assert {"admin.user_update", "admin.plan_set", "auth.register"} <= actions
    logs = client.get("/api/admin/audit-logs", headers=admin["headers"], params={"action": "admin."}).json()
    assert logs["total"] >= 2 and all(l["action"].startswith("admin.") for l in logs["items"])
    assert client.get("/api/admin/audit-logs", headers=student["headers"]).status_code in (401, 403)


def test_admin_question_lifecycle_and_visibility(client, admin, pro):
    created = client.post("/api/admin/questions", headers=admin["headers"], json={**QUESTION, "status": "draft"})
    assert created.status_code == 201, created.text
    qid = created.json()["id"]
    assert qid not in {q["id"] for q in client.get("/api/questions", headers=pro["headers"], params={"limit": 100}).json()["items"]}  # drafts are invisible to learners
    assert client.post(f"/api/admin/questions/{qid}/status", headers=admin["headers"], json={"status": "approved"}).status_code == 200
    seen = client.get("/api/questions", headers=pro["headers"], params={"limit": 100, "exam": "medical-school"}).json()["items"]
    assert qid in {q["id"] for q in seen}
    bad = {**QUESTION, "correct_key": "E", "options": QUESTION["options"][:4]}
    assert client.post("/api/admin/questions", headers=admin["headers"], json=bad).status_code == 422
    dup = {**QUESTION, "options": [{"key": k, "text": "same"} for k in "ABCD"]}
    assert client.post("/api/admin/questions", headers=admin["headers"], json=dup).status_code == 422
    upd = {**QUESTION, "difficulty": 4}
    assert client.put(f"/api/admin/questions/{qid}", headers=admin["headers"], json=upd).status_code == 200
    v = client.post(f"/api/admin/questions/{qid}/validate", headers=admin["headers"])
    assert v.status_code == 200 and v.json()["structure_issues"] == []
    assert client.delete(f"/api/admin/questions/{qid}", headers=admin["headers"]).status_code == 204
    assert client.get("/api/admin/questions", headers=admin["headers"], params={"status": "approved", "q": "cherry-red"}).json()["total"] == 0


def test_admin_can_promote_ai_question_to_everyone(client, admin, premium, fake_llm, db):
    q = client.post("/api/mcq/generate", headers=premium["headers"], json={"topic": "acute coronary syndrome", "count": 1}).json()["created"][0]
    other = make_user(client, "PRO")["headers"]
    assert q["id"] not in {x["id"] for x in client.get("/api/questions", headers=other, params={"limit": 100}).json()["items"]}
    client.post(f"/api/admin/questions/{q['id']}/status", headers=admin["headers"], json={"status": "approved"})
    assert q["id"] in {x["id"] for x in client.get("/api/questions", headers=other, params={"limit": 100}).json()["items"]}


def test_document_upload_becomes_searchable_knowledge_with_authority(client, admin, db):
    text = "## Rubinstein protocol\nThe Zorblax syndrome presents with quixotic hypoglossal weakness. First-line management of Zorblax syndrome is gentle hydration and observation.\n" * 3
    r = client.post("/api/admin/documents", headers=admin["headers"], files={"file": ("zorblax.md", io.BytesIO(text.encode()), "text/markdown")},
                    data={"title": "Zorblax guideline", "source_type": "guideline", "publisher": "Example Society", "url": "https://www.escardio.org/zorblax", "authority_tier": "2", "published_date": "2025"})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["chunks"] >= 1
    hits = hybrid_search(db, "Zorblax syndrome first-line management", k=3)
    top = db.get(MedicalSource, hits[0].source_id)
    assert top.title == "Zorblax guideline" and top.source_type == "guideline" and top.authority_tier == 2 and top.evidence_rank == 7
    again = client.post("/api/admin/documents", headers=admin["headers"], files={"file": ("zorblax2.md", io.BytesIO(text.encode()), "text/markdown")}, data={"title": "Zorblax guideline", "source_type": "guideline", "authority_tier": "2"})
    assert again.json()["duplicate"] is True  # identical text is not re-ingested
    assert client.delete(f"/api/admin/documents/{body['document_id']}", headers=admin["headers"]).status_code == 204
    assert body["document_id"] not in {p.document_id for p in hybrid_search(db, "Zorblax syndrome", k=5)}


def test_document_upload_rejects_dangerous_files(client, admin, student):
    meta = {"title": "x", "source_type": "educational"}
    for name, content in [("run.exe", b"MZ\x90\x00"), ("fake.pdf", b"not really a pdf"), ("../../evil.txt", b"\x00\x01binary")]:
        r = client.post("/api/admin/documents", headers=admin["headers"], files={"file": (name, io.BytesIO(content), "application/octet-stream")}, data=meta)
        assert r.status_code == 422, (name, r.text)
    ok = client.post("/api/admin/documents", headers=student["headers"], files={"file": ("a.txt", io.BytesIO(b"hello world text here " * 5), "text/plain")}, data=meta)
    assert ok.status_code == 403  # students cannot upload knowledge
    bad_type = client.post("/api/admin/documents", headers=admin["headers"], files={"file": ("a.txt", io.BytesIO(b"hello world text " * 5), "text/plain")}, data={"title": "x", "source_type": "made_up"})
    assert bad_type.status_code == 422


def test_source_management_updates_ranking_and_blocks_deletion_when_cited(client, admin, premium, fake_llm, db):
    src = client.post("/api/admin/sources", headers=admin["headers"], json={"title": "Society guideline on hypertension", "source_type": "guideline", "url": "https://www.escardio.org/hypertension", "published_date": "2024"}).json()
    assert src["authority_tier"] == 2 and src["evidence_rank"] == 7 and src["publisher"]
    assert client.post("/api/admin/sources", headers=admin["headers"], json={"title": "Dup", "url": "https://www.escardio.org/hypertension"}).status_code == 409
    upd = client.put(f"/api/admin/sources/{src['id']}", headers=admin["headers"], json={"title": "Society guideline on hypertension", "source_type": "guideline", "authority_tier": 1, "url": "https://www.escardio.org/hypertension"}).json()
    assert upd["authority_tier"] == 1 and upd["authority_score"] == 1.0
    chat = client.post("/api/chat", headers=premium["headers"], json={"message": "Explain heart failure treatment"}).json()
    cited_id = chat["message"]["citations"][0]["id"]
    assert client.delete(f"/api/admin/sources/{cited_id}", headers=admin["headers"]).status_code == 409


def test_case_and_osce_admin_validation(client, admin, db):
    assert client.post("/api/admin/cases", headers=admin["headers"], json={"title": "Empty case", "data": {"patient": {}}}).status_code == 422
    good = next(c for c in client.get("/api/admin/cases", headers=admin["headers"]).json()["items"])
    assert good["issues"] == [] and good["status"] == "approved"
    full = client.get(f"/api/admin/cases/{good['id']}", headers=admin["headers"]).json()
    assert "diagnosis" in full["data"]  # admins can see the answer key; learners cannot
    assert client.post("/api/admin/osce", headers=admin["headers"], json={"title": "Bad station", "station_type": "history", "checklist": [{"id": "c1", "text": "t", "topic": "ghost"}], "patient_state": {"facts": []}}).status_code == 422
    assert client.get("/api/admin/osce", headers=admin["headers"]).json()["items"]
    assert client.get("/api/admin/cases", headers=make_user(client, "PREMIUM")["headers"]).status_code == 403


def test_ai_case_generation_is_saved_for_review_with_schema_check(client, admin, fake_llm):
    r = client.post("/api/admin/cases/generate", headers=admin["headers"], json={"topic": "acute coronary syndrome", "specialty": "Cardiology"})
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "pending_review" and body["schema_issues"]  # the fake returns an incomplete case -> issues are reported, never auto-approved
    learner = make_user(client, "PREMIUM")["headers"]
    assert body["id"] not in {c["id"] for c in client.get("/api/cases", headers=learner).json()["items"]}


def test_exam_architecture_is_extensible(client, admin, pro, db):
    r = client.post("/api/admin/exams", headers=admin["headers"], json={"code": "plab-1", "name": "PLAB 1", "category": "UK licensing", "region": "United Kingdom", "config": {"question_count": 20, "minutes": 30}})
    assert r.status_code == 201
    eid = r.json()["id"]
    assert client.post("/api/admin/exams", headers=admin["headers"], json={"code": "plab-1", "name": "dup"}).status_code == 409
    qids = [q["id"] for q in client.get("/api/questions", headers=pro["headers"], params={"limit": 6, "language": "en"}).json()["items"]]
    assert client.post(f"/api/admin/exams/{eid}/questions", headers=admin["headers"], json=qids).json()["added"] == 6
    s = client.post("/api/practice/sessions", headers=pro["headers"], json={"mode": "exam", "exam_code": "plab-1", "count": 5}).json()
    assert len(s["questions"]) == 5 and s["time_limit_s"] == 480  # 30 min / 20 questions, scaled to 5 questions and rounded to whole minutes


def test_curriculum_admin_and_analytics(client, admin, premium, fake_llm):
    sid = client.post("/api/admin/subjects", headers=admin["headers"], json={"slug": "test-dermatology", "name": "Dermatology", "translations": {"ar": {"name": "الأمراض الجلدية"}}}).json()["id"]
    assert client.post(f"/api/admin/subjects/{sid}/topics", headers=admin["headers"], json={"slug": "psoriasis", "name": "Psoriasis"}).status_code == 201
    subs = client.get("/api/subjects", headers=premium["headers"], params={"lang": "ar"}).json()["items"]
    derm = next(s for s in subs if s["slug"] == "test-dermatology")
    assert derm["name"] == "الأمراض الجلدية" and derm["name_en"] == "Dermatology" and derm["topics"][0]["name"] == "Psoriasis"
    client.post("/api/chat", headers=premium["headers"], json={"message": "What is psoriasis?"})
    a = client.get("/api/admin/analytics", headers=admin["headers"]).json()
    assert a["users"]["total"] >= 3 and a["content"]["sources"] > 0 and a["engagement"]["assistant_messages"] >= 1 and "by_plan" in a["users"] and "hit_rate" in a["cache"]


def test_admin_ai_validate_reports_each_role(client, admin, fake_llm):
    out = client.post("/api/admin/ai/validate", headers=admin["headers"]).json()
    assert set(out) == {"reasoning", "research", "fast"} and all(v["ok"] for v in out.values())
    health = client.get("/api/admin/ai/health", headers=admin["headers"]).json()
    assert health["roles"]["reasoning"] and health["embedding"]["provider"] == "local"


def test_seed_content_integrity(db):
    assert db.scalar(select(Question.id).where(Question.language == "ar", Question.status == "approved"))
    docs = db.scalars(select(Document)).all()
    assert len(docs) >= 20
    sources = db.scalars(select(MedicalSource).where(MedicalSource.origin == "seed")).all()
    assert all(s.source_type == "educational" and not s.url and not s.doi and not s.pmid for s in sources)  # seed content never pretends to be a paper/guideline
    for q in db.scalars(select(Question).where(Question.origin == "seed")):
        keys = [o["key"] for o in q.options]
        assert q.correct_key in keys and len(set(o["text"] for o in q.options)) == len(keys) and len(q.explanation) > 40


def test_admin_user_list_shows_when_a_granted_plan_ends(client, admin, student):
    def row():
        items = client.get("/api/admin/users", headers=admin["headers"], params={"q": student["email"]}).json()["items"]
        return next(u for u in items if u["id"] == student["id"])

    assert row()["plan"] == "FREE" and row()["plan_expires_at"] is None
    client.put(f"/api/admin/users/{student['id']}/subscription", headers=admin["headers"], json={"plan": "PRO", "days": 30})
    r = row()
    assert r["plan"] == "PRO" and r["plan_expires_at"] is not None
    client.put(f"/api/admin/users/{student['id']}/subscription", headers=admin["headers"], json={"plan": "PREMIUM"})  # no days = no end date
    assert row()["plan"] == "PREMIUM" and row()["plan_expires_at"] is None
