"""The draft generator creates a missing subject only together with its drafts, asks for review, and skips topics that are already covered."""

from __future__ import annotations

from sqlalchemy import delete, select

from app.db import session as dbsession
from app.db.models import Question, Subject, Topic
from app.seed import curriculum, generate_drafts


def _cleanup(slug: str) -> None:
    with dbsession.SessionLocal() as db:
        subject = db.scalar(select(Subject).where(Subject.slug == slug))
        if subject:
            db.execute(delete(Question).where(Question.subject_id == subject.id))
            db.execute(delete(Topic).where(Topic.subject_id == subject.id))
            db.delete(subject)
            db.commit()


def test_the_extra_subjects_are_complete_and_translated():
    assert len(curriculum.EXTRA_SUBJECTS) >= 8
    existing = {s["slug"] for s in curriculum.SUBJECTS}
    for s in curriculum.EXTRA_SUBJECTS:
        assert s["slug"] not in existing
        assert set(s["tr"]) == {"ar", "ru", "de"} and all(s["tr"].values())
        assert len(s["topics"]) >= 6


def test_drafts_are_requested_for_review_and_covered_topics_are_skipped(client, admin, monkeypatch):
    calls: list[dict] = []

    def fake(db, user_id, **kw):
        calls.append(kw)
        rows = []
        for i in range(kw["count"]):
            q = Question(stem=f"Draft {len(calls)}-{i} about {kw['topic_text']}", options=[{"key": k, "text": k} for k in "ABCDE"], correct_key="A", explanation="x",
                         difficulty=3, subject_id=kw["subject_id"], topic_id=kw["topic_id"], language="en", status="pending_review", origin="ai", created_by=user_id)
            db.add(q)
            rows.append(q)
        db.commit()
        return {"created": rows, "rejected": []}

    monkeypatch.setattr(generate_drafts.qsvc, "generate_questions", fake)
    try:
        first = generate_drafts.run(["anatomy"], per_topic=4, max_topics=2, thin=None)
        assert first["anatomy"] == {"drafts_made": 8, "topics_skipped": 0, "topics_failed": 0}
        assert calls and all(c["require_review"] is True for c in calls) and all(c["count"] <= 3 for c in calls)
        with dbsession.SessionLocal() as db:
            subject = db.scalar(select(Subject).where(Subject.slug == "anatomy"))
            assert subject and subject.translations["ar"]["name"] == "التشريح"
            assert {q.status for q in db.scalars(select(Question).where(Question.subject_id == subject.id))} == {"pending_review"}
        again = generate_drafts.run(["anatomy"], per_topic=4, max_topics=2, thin=None)
        assert again["anatomy"] == {"drafts_made": 0, "topics_skipped": 2, "topics_failed": 0}
    finally:
        _cleanup("anatomy")
