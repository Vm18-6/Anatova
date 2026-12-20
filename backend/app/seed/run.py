"""Idempotent seeding of reference content: `python -m app.seed [--demo]`."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import settings
from app.core.security import hash_password
from app.db import session as dbsession
from app.db.models import ClinicalCase, Drug, DocumentChunk, Exam, MedicalSource, OSCEStation, Profile, Question, QuestionExam, Subject, Subscription, Topic, User
from app.rag import index as rag_index
from app.rag import ingest as rag_ingest
from app.research.source_ranking import EVIDENCE_RANK, tier_score
from app.seed import cases as case_data
from app.seed import curriculum, drugs, knowledge, osce, questions
from app.seed.clinical_corrections_2026_12 import reference_for, seed_alias
from app.seed.curriculum_2026_12 import ensure_outline
from app.seed.emergency_clarifications_2026_12 import added_references, previous_stem

logger = logging.getLogger("anatova.seed")

DEMO_PASSWORD = "Demo-Passw0rd!2026"  # development-only; --demo refuses to run in production
DEMO_USERS = [("free@anatova.local", "FREE", "Free Demo"), ("pro@anatova.local", "PRO", "Pro Demo"), ("premium@anatova.local", "PREMIUM", "Premium Demo")]


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def seed_curriculum(db: Session) -> dict:
    subj_ids: dict[str, str] = {}
    for i, s in enumerate(curriculum.SUBJECTS):
        row = db.scalar(select(Subject).where(Subject.slug == s["slug"]))
        if not row:
            row = Subject(slug=s["slug"], name=s["name"], icon=s["icon"], sort_order=i, translations={k: {"name": v} for k, v in s["tr"].items()})
            db.add(row)
            db.flush()
        subj_ids[s["slug"]] = row.id
        for t in s["topics"]:
            if not db.scalar(select(Topic).where(Topic.subject_id == row.id, Topic.slug == slugify(t))):
                db.add(Topic(subject_id=row.id, slug=slugify(t), name=t, specialty=s["name"]))
    for e in curriculum.EXAMS:
        if not db.scalar(select(Exam).where(Exam.code == e["code"])):
            db.add(Exam(code=e["code"], name=e["name"], category=e["category"], region=e["region"], description=e["description"], config=e["config"], min_plan="PRO"))
    db.flush()
    ensure_outline(db.connection())
    db.commit()
    return subj_ids


def _topic_id(db: Session, subject_id: str, name: str) -> str:
    t = db.scalar(select(Topic).where(Topic.subject_id == subject_id, Topic.slug == slugify(name)))
    if not t:
        t = Topic(subject_id=subject_id, slug=slugify(name), name=name)
        db.add(t)
        db.flush()
    return t.id


def _sync_review_hold(db: Session, src: MedicalSource) -> None:
    """A topic pack seeded before the review hold existed (or whose status was edited) gets its chunks' hold flag brought in line with the source's status."""
    if not (src.extra or {}).get("topic_id"):
        return
    want = (src.extra or {}).get("review_status") == "medical_review_required"
    changed = False
    for c in db.scalars(select(DocumentChunk).where(DocumentChunk.source_id == src.id)):
        if bool((c.meta or {}).get("review_hold")) != want:
            c.meta = {**(c.meta or {}), "review_hold": want}
            flag_modified(c, "meta")
            changed = True
    if changed:
        db.commit()
        rag_index.invalidate()


def seed_knowledge(db: Session, subj_ids: dict[str, str]) -> int:
    n = 0
    for d in [*knowledge.DOCS, *knowledge.load_packs()]:
        have = db.scalar(select(MedicalSource).where(MedicalSource.title == d["title"], MedicalSource.origin == "seed"))
        if have:
            _sync_review_hold(db, have)
            continue
        src = MedicalSource(
            title=d["title"], source_type="educational", evidence_rank=EVIDENCE_RANK["educational"], authority_tier=3, authority_score=tier_score(3), publisher=knowledge.PUBLISHER,
            published_date="2026", origin="seed", is_trusted=True, source_kind="reference", language="en", abstract=d["text"][:400].replace("## ", ""), extra={"note": "Curated educational summary; not a guideline or primary literature.", **d.get("extra", {})},
        )
        db.add(src)
        db.flush()
        rag_ingest.ingest_text(db, title=d["title"], text=d["text"], source=src, subject_id=subj_ids.get(d["subject"]), language="en")
        n += 1
    return n


def _content_hash(options: list[dict], key: str, explanation: str, difficulty: int) -> str:
    return hashlib.sha256(json.dumps([options, key, explanation, difficulty], ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def _sync_seeded_question(row: Question, options: list[dict], key: str, explanation: str, difficulty: int) -> int:
    """A correction made to the authored text (the keyed answer, an option, the explanation) must reach a database that already holds the question.
    Only rows still holding what the seed last wrote are touched: the hash recorded at seeding time tells an administrator's edit from the seed's own text.
    Rows seeded before the hash existed count as untouched. Returns 1 when the row was changed."""
    if row.origin != "seed":
        return 0
    new_hash = _content_hash(options, key, explanation, difficulty)
    have = (row.validation or {}).get("seed_hash")
    current = _content_hash(row.options, row.correct_key, row.explanation, row.difficulty)
    if have == new_hash or (have and have != current):  # up to date, or edited by a person since the seed wrote it
        return 0
    if current == new_hash:  # same text, hash just missing
        row.validation = {**(row.validation or {}), "seed_hash": new_hash}
        return 0
    row.options, row.correct_key, row.explanation, row.difficulty = options, key, explanation, difficulty
    row.validation = {**(row.validation or {}), "seed_hash": new_hash}
    return 1


def _refresh_untouched(row, fields: dict) -> int:
    """Bring a seeded drug card or OSCE station up to date with a corrected seed text, but only if nobody has edited the row since it was created
    (an edit moves `updated_at` away from `created_at`). Our own refresh puts `updated_at` back, so the next correction can be applied too."""
    if row.updated_at is not None and row.created_at is not None and abs((row.updated_at - row.created_at).total_seconds()) > 2:
        return 0
    if all(getattr(row, k) == v for k, v in fields.items()):
        return 0
    for k, v in fields.items():
        setattr(row, k, v)
    row.updated_at = row.created_at
    flag_modified(row, "updated_at")  # same value as before, so without this the column's onupdate would stamp "now" and the row would look edited
    return 1


def seed_questions(db: Session, subj_ids: dict[str, str]) -> int:
    exam_ids = {e.code: e.id for e in db.scalars(select(Exam))}
    n = 0
    for lang, items in questions.LANG_SETS:
        for subj, topic, diff, stem, opts, correct, expl, exams in items:
            options = [{"key": "ABCDE"[i], "text": t} for i, t in enumerate(opts)]
            existing = db.scalar(select(Question).where(Question.stem == stem, Question.language == lang))
            alias = previous_stem(seed_alias(stem))
            if existing is None and alias != stem:
                # Preserve deployments predating the stem correction; the data migration updates this row.
                existing = db.scalar(select(Question).where(Question.stem == alias, Question.language == lang, Question.origin == "seed"))
                if existing is not None:
                    continue
            if existing:
                n += _sync_seeded_question(existing, options, "ABCDE"[correct], expl, diff)
                continue
            sid = subj_ids[subj]
            q = Question(
                stem=stem, options=options, correct_key="ABCDE"[correct], explanation=expl, difficulty=diff, subject_id=sid,
                topic_id=_topic_id(db, sid, topic), specialty=curriculum_name(subj), source="ANATOVA authored question", references=[*reference_for(stem), *added_references(stem)], language=lang, status="approved", origin="seed",
                validation={"by": "seed", "structure_issues": [], "llm_checked": False, "seed_hash": _content_hash(options, "ABCDE"[correct], expl, diff)},
            )
            db.add(q)
            db.flush()
            codes = {questions.EXAM_MAP[e] for e in exams}
            if lang == "en":
                codes.add("medical-school")
            for c in codes:
                db.add(QuestionExam(question_id=q.id, exam_id=exam_ids[c]))
            n += 1
    db.commit()
    return n


def curriculum_name(slug: str) -> str:
    return next((s["name"] for s in curriculum.SUBJECTS if s["slug"] == slug), "")


def seed_cases(db: Session, subj_ids: dict[str, str]) -> int:
    from app.services.cases import validate_case_schema

    n = 0
    for c in case_data.CASES:
        if db.scalar(select(ClinicalCase.id).where(ClinicalCase.title == c["title"])):
            continue
        issues = validate_case_schema(c["data"])
        if issues:
            raise RuntimeError(f"Seed case '{c['title']}' invalid: {issues}")
        db.add(ClinicalCase(title=c["title"], specialty=c["specialty"], subject_id=subj_ids.get(c["subject"]), difficulty=c["difficulty"], status="approved", origin="seed", data=c["data"]))
        n += 1
    db.commit()
    return n


def seed_osce(db: Session) -> int:
    from app.services.osce import validate_station_schema

    n = 0
    for s in osce.STATIONS:
        issues = validate_station_schema(s)
        if issues:
            raise RuntimeError(f"Seed station '{s['title']}' invalid: {issues}")
        existing = db.scalar(select(OSCEStation).where(OSCEStation.title == s["title"]))
        if existing:
            n += _refresh_untouched(existing, {k: v for k, v in s.items() if k != "title"})
            continue
        db.add(OSCEStation(**{k: v for k, v in s.items()}, status="approved", origin="seed"))
        n += 1
    db.commit()
    return n


def seed_drugs(db: Session) -> int:
    n = 0
    for d in drugs.DRUGS:
        existing = db.scalar(select(Drug).where(Drug.generic_name == d["generic_name"]))
        if existing:
            n += _refresh_untouched(existing, {k: v for k, v in d.items() if k != "generic_name"})
            continue
        db.add(Drug(**d, dosing=[], references=[], status="approved"))
        n += 1
    db.commit()
    return n


def seed_demo_users(db: Session) -> list[str]:
    if settings.is_production:
        raise RuntimeError("Demo users must never be created in production.")
    created = []
    for email, plan, name in DEMO_USERS:
        if db.scalar(select(User).where(User.email == email)):
            continue
        u = User(email=email, password_hash=hash_password(DEMO_PASSWORD), role="student")
        db.add(u)
        db.flush()
        db.add(Profile(user_id=u.id, full_name=name, level="student", language="en"))
        db.add(Subscription(user_id=u.id, plan=plan, status="active", source="admin"))
        created.append(email)
    db.commit()
    return created


def run(demo: bool = False) -> dict:
    with dbsession.SessionLocal() as db:
        subj = seed_curriculum(db)
        result = {
            "knowledge_docs": seed_knowledge(db, subj), "questions": seed_questions(db, subj), "cases": seed_cases(db, subj), "osce_stations": seed_osce(db), "drugs": seed_drugs(db),
        }
        if demo:
            result["demo_users"] = seed_demo_users(db)
        return result


def main() -> None:
    ap = argparse.ArgumentParser(description="Seed ANATOVA reference content (idempotent).")
    ap.add_argument("--demo", action="store_true", help="also create demo users (development only)")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO)
    print(run(demo=args.demo))
    if args.demo:
        print(f"Demo accounts (development only): free@/pro@/premium@anatova.local  password: {DEMO_PASSWORD}")


if __name__ == "__main__":
    main()

