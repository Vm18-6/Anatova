"""Idempotent seeding of reference content: `python -m app.seed [--demo]`."""

from __future__ import annotations

import argparse
import logging
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.db import session as dbsession
from app.db.models import ClinicalCase, Drug, Exam, MedicalSource, OSCEStation, Profile, Question, QuestionExam, Subject, Subscription, Topic, User
from app.rag import ingest as rag_ingest
from app.research.source_ranking import EVIDENCE_RANK, tier_score
from app.seed import cases as case_data
from app.seed import curriculum, drugs, knowledge, osce, questions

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
    db.commit()
    return subj_ids


def _topic_id(db: Session, subject_id: str, name: str) -> str:
    t = db.scalar(select(Topic).where(Topic.subject_id == subject_id, Topic.slug == slugify(name)))
    if not t:
        t = Topic(subject_id=subject_id, slug=slugify(name), name=name)
        db.add(t)
        db.flush()
    return t.id


def seed_knowledge(db: Session, subj_ids: dict[str, str]) -> int:
    n = 0
    for d in knowledge.DOCS:
        if db.scalar(select(MedicalSource).where(MedicalSource.title == d["title"], MedicalSource.origin == "seed")):
            continue
        src = MedicalSource(
            title=d["title"], source_type="educational", evidence_rank=EVIDENCE_RANK["educational"], authority_tier=3, authority_score=tier_score(3), publisher=knowledge.PUBLISHER,
            published_date="2026", origin="seed", is_trusted=True, source_kind="reference", language="en", abstract=d["text"][:400].replace("## ", ""), extra={"note": "Curated educational summary; not a guideline or primary literature."},
        )
        db.add(src)
        db.flush()
        rag_ingest.ingest_text(db, title=d["title"], text=d["text"], source=src, subject_id=subj_ids.get(d["subject"]), language="en")
        n += 1
    return n


def seed_questions(db: Session, subj_ids: dict[str, str]) -> int:
    exam_ids = {e.code: e.id for e in db.scalars(select(Exam))}
    n = 0
    for lang, items in questions.LANG_SETS:
        for subj, topic, diff, stem, opts, correct, expl, exams in items:
            if db.scalar(select(Question.id).where(Question.stem == stem)):
                continue
            sid = subj_ids[subj]
            q = Question(
                stem=stem, options=[{"key": "ABCDE"[i], "text": t} for i, t in enumerate(opts)], correct_key="ABCDE"[correct], explanation=expl, difficulty=diff, subject_id=sid,
                topic_id=_topic_id(db, sid, topic), specialty=curriculum_name(subj), source="ANATOVA authored question", references=[], language=lang, status="approved", origin="seed",
                validation={"by": "seed", "structure_issues": [], "llm_checked": False},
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
        if db.scalar(select(OSCEStation.id).where(OSCEStation.title == s["title"])):
            continue
        issues = validate_station_schema(s)
        if issues:
            raise RuntimeError(f"Seed station '{s['title']}' invalid: {issues}")
        db.add(OSCEStation(**{k: v for k, v in s.items()}, status="approved", origin="seed"))
        n += 1
    db.commit()
    return n


def seed_drugs(db: Session) -> int:
    n = 0
    for d in drugs.DRUGS:
        if db.scalar(select(Drug.id).where(Drug.generic_name == d["generic_name"])):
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

