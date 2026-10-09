"""Topic summaries delivered as JSON enter the knowledge base as educational sources, with their review status kept and no reference shown as a citation."""

from __future__ import annotations

from sqlalchemy import select

from app.db.models import MedicalSource
from app.seed import knowledge
from app.seed import run as seed


def test_every_pack_file_is_complete():
    docs = knowledge.load_packs()
    assert len(docs) == 10 and len({d["title"] for d in docs}) == 10
    for d in docs:
        assert d["extra"]["topic_id"].startswith("CPH-") and d["extra"]["references"], d["title"]
        assert d["extra"]["review_status"] in {"medical_review_required", "editorial_review_required"}
        assert d["text"].startswith("## Learning objectives") and "## " in d["text"][20:]


def test_packs_are_seeded_once_as_educational_sources_marked_for_review(db):
    seed.seed_knowledge(db, {"pharmacology": None})
    db.commit()
    rows = [x for x in db.scalars(select(MedicalSource).where(MedicalSource.title.like("%educational summary"))) if (x.extra or {}).get("topic_id")]
    assert len(rows) >= 10  # (a database that already held them keeps its rows)
    r = next(x for x in rows if x.extra["topic_id"] == "CPH-006")
    assert r.source_type == "educational" and r.extra["review_status"] in {"editorial_review_required", "medical_review_required"} and "Anticoagulants" in r.title
    assert seed.seed_knowledge(db, {"pharmacology": None}) == 0  # idempotent


def test_a_pack_topic_is_found_by_retrieval(db):
    from app.rag.retrieval import hybrid_search

    seed.seed_knowledge(db, {"pharmacology": None})
    db.commit()
    hits = hybrid_search(db, "Why is the INR not used to measure the effect of apixaban or rivaroxaban?", k=6)
    titles = [db.get(MedicalSource, h.source_id).title for h in hits if h.source_id]
    assert any("Anticoagulants" in t for t in titles), titles


def _titles(db, hits):
    return [db.get(MedicalSource, h.source_id).title for h in hits if h.source_id]


def test_a_high_risk_summary_is_not_retrieved_until_a_physician_approves_it(db):
    from app.rag.retrieval import hybrid_search
    from app.seed import approve_topic

    seed.seed_knowledge(db, {"pharmacology": None})
    db.commit()
    q = "What are the contraindications to alteplase thrombolysis and the risk of bleeding?"
    assert not any("Fibrinolytic" in t for t in _titles(db, hybrid_search(db, q, k=8))), "held topic was retrieved"
    assert approve_topic.approve.__doc__
    try:
        n = approve_topic.approve(db, "CPH-008", "Dr Test, cardiology", "checked in a test")
        assert n > 0
        assert any("Fibrinolytic" in t for t in _titles(db, hybrid_search(db, q, k=8)))
        src = next(s for s in approve_topic.packs(db) if s.extra["topic_id"] == "CPH-008")
        assert src.extra["review_status"] == "approved" and src.extra["reviewed_by"].startswith("Dr Test")
    finally:  # the shared test database: put the topic back on hold
        from app.db.models import DocumentChunk
        from sqlalchemy.orm.attributes import flag_modified

        src = next(s for s in approve_topic.packs(db) if s.extra["topic_id"] == "CPH-008")
        src.extra = {**src.extra, "review_status": "medical_review_required"}
        flag_modified(src, "extra")
        for c in db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == src.id)):
            c.meta = {**c.meta, "review_hold": True}
            flag_modified(c, "meta")
        db.commit()
        from app.rag import index as rag_index

        rag_index.invalidate()


def test_the_hold_can_be_switched_off(db, monkeypatch):
    from app.core.config import settings
    from app.rag.retrieval import hybrid_search

    seed.seed_knowledge(db, {"pharmacology": None})
    db.commit()
    monkeypatch.setattr(settings, "HOLD_UNREVIEWED_SOURCES", False)
    assert any("Antiplatelet" in t for t in _titles(db, hybrid_search(db, "How do P2Y12 inhibitors such as clopidogrel and ticagrelor differ?", k=8)))


def test_an_answer_that_draws_on_a_draft_summary_says_so(client, premium, fake_llm):
    r = client.post("/api/chat", headers=premium["headers"], json={"message": "Why is the INR not used to measure the effect of apixaban or rivaroxaban?", "language": "en"})
    assert r.status_code == 200, r.text
    m = r.json()["message"]
    assert "have not reviewed yet" in m["content"] or "has not reviewed yet" in m["content"] or "not reviewed yet" in m["content"], m["content"][-300:]


def test_running_the_seed_again_puts_a_missing_hold_back(db):
    """A database seeded before the hold existed is repaired by the next seed run, without touching an approved topic."""
    from sqlalchemy.orm.attributes import flag_modified

    from app.db.models import DocumentChunk

    seed.seed_knowledge(db, {"pharmacology": None})
    src = next(s for s in db.scalars(select(MedicalSource)) if (s.extra or {}).get("topic_id") == "CPH-009")
    for c in db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == src.id)):
        c.meta = {**c.meta, "review_hold": False}
        flag_modified(c, "meta")
    db.commit()
    seed.seed_knowledge(db, {"pharmacology": None})
    assert all(c.meta.get("review_hold") for c in db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == src.id)))
