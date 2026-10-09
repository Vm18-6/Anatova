"""Draft exam questions for the subjects the bank lacks (and for thin ones), for a physician to review. Nothing here reaches a learner by itself.

    cd backend
    python -m app.seed.generate_drafts --subjects anatomy physiology --per-topic 6 --max-topics 8
    python -m app.seed.generate_drafts --thin 30            # every subject with fewer than 30 approved questions

Each question is written by the platform's own generator (grounded in retrieved sources, structurally validated, checked against the topic) and saved
with status `pending_review`: learners see only what an administrator approves in **Admin > Content review**. A subject that does not exist yet is
created (with its topics from `EXTRA_SUBJECTS`) the first time drafts are made for it, so an empty subject is never shown. It needs an AI key and, for
grounding, the knowledge base. Resumable: topics that already hold enough drafts or questions are skipped.
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy import func, select

from app.ai import router as llm
from app.db import session as dbsession
from app.db.models import Question, Subject, Topic, User
from app.seed.curriculum import EXTRA_SUBJECTS
from app.seed.run import slugify
from app.services import questions as qsvc


def _ensure_subject(db, spec: dict) -> Subject:  # noqa: ANN001
    row = db.scalar(select(Subject).where(Subject.slug == spec["slug"]))
    if not row:
        order = (db.scalar(select(func.max(Subject.sort_order))) or 0) + 1
        row = Subject(slug=spec["slug"], name=spec["name"], icon=spec["icon"], sort_order=order, translations={k: {"name": v} for k, v in spec["tr"].items()})
        db.add(row)
        db.flush()
    for t in spec["topics"]:
        if not db.scalar(select(Topic).where(Topic.subject_id == row.id, Topic.slug == slugify(t))):
            db.add(Topic(subject_id=row.id, slug=slugify(t), name=t, specialty=spec["name"]))
    db.commit()
    return row


def _count(db, topic_id: str) -> int:  # noqa: ANN001
    return db.scalar(select(func.count()).select_from(Question).where(Question.topic_id == topic_id, Question.status.in_(("approved", "pending_review", "validated")))) or 0


def run(slugs: list[str], per_topic: int, max_topics: int, thin: int | None) -> dict:
    report: dict[str, dict] = {}
    with dbsession.SessionLocal() as db:
        admin = db.scalar(select(User).where(User.role == "admin"))
        if not admin:
            raise SystemExit("There is no administrator account to attribute the drafts to.")
        specs = {s["slug"]: s for s in EXTRA_SUBJECTS}
        targets: list[Subject] = []
        for slug in slugs:
            if slug in specs:
                targets.append(_ensure_subject(db, specs[slug]))
            elif (row := db.scalar(select(Subject).where(Subject.slug == slug))):
                targets.append(row)
            else:
                raise SystemExit(f"unknown subject: {slug}")
        if thin:
            for row in db.scalars(select(Subject)):
                approved = db.scalar(select(func.count()).select_from(Question).where(Question.subject_id == row.id, Question.status == "approved")) or 0
                if approved < thin and row not in targets:
                    targets.append(row)
        for subject in targets:
            made = skipped = failed = 0
            topics = list(db.scalars(select(Topic).where(Topic.subject_id == subject.id).order_by(Topic.name)))[:max_topics]
            for topic in topics:
                have = _count(db, topic.id)
                if have >= per_topic:
                    skipped += 1
                    continue
                want = per_topic - have
                while want > 0:
                    n = min(3, want)  # three vignettes per call keeps each call inside the model's per-minute limit
                    out = qsvc.generate_questions(
                        db, admin.id, topic_text=f"{topic.name} ({subject.name})", subject_id=subject.id, topic_id=topic.id, difficulty=3, count=n,
                        language="en", require_review=True,
                    )
                    got = len(out.get("created", []))
                    made += got
                    if not got:
                        failed += 1
                        break
                    want -= got
            report[subject.slug] = {"drafts_made": made, "topics_skipped": skipped, "topics_failed": failed}
            print(f"{subject.slug}: {made} drafts, {skipped} topics already covered, {failed} calls without a result", flush=True)
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--subjects", nargs="*", default=[], help="subject slugs: " + ", ".join(s["slug"] for s in EXTRA_SUBJECTS) + " or any existing one")
    ap.add_argument("--per-topic", type=int, default=6)
    ap.add_argument("--max-topics", type=int, default=10)
    ap.add_argument("--thin", type=int, default=None, help="also every subject with fewer than N approved questions")
    a = ap.parse_args()
    if not a.subjects and not a.thin:
        sys.exit("give --subjects and/or --thin")
    if not llm.has_llm():
        sys.exit("No AI provider is configured: set GROQ_API_KEY (or another) in .env first.")
    print(run(a.subjects, a.per_topic, a.max_topics, a.thin))
