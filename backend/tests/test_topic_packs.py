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
