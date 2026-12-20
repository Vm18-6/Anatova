from __future__ import annotations

import random
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.api.localize import LocalizedRoute
from app.core.deps import feature_required, get_current_user
from app.core.security import utcnow
from app.core.languages import ACTIVE_LANGUAGES, ACTIVE_LANGUAGE_PATTERN, LOCALE_EXCLUSIVE_EXAMS, active_language, exam_languages, published_exam, question_languages
from app.db.models import Exam, PracticeSession, Profile, Progress, Question, QuestionAttempt, QuestionExam, Subject, Topic, User
from app.db.session import get_db
from app.services import entitlements as ent
from app.services import progress as prog
from app.services.personalization import learner_context, recommended_difficulty
from app.services.questions import generate_questions, topic_label
from app.services.question_variants import preferred_variant_ids

router = APIRouter(tags=["mcq"], route_class=LocalizedRoute)


# ----------------------------------------------------------------------------- helpers


def visible_filter(user: User):
    return and_(Question.language.in_(ACTIVE_LANGUAGES), or_(
        Question.status == "approved",
        and_(Question.created_by == user.id, Question.status.in_(["validated", "pending_review"])),
    ))


def question_out(q: Question, reveal: bool = False) -> dict:
    d = {
        "id": q.id, "stem": q.stem, "options": q.options, "difficulty": q.difficulty, "subject_id": q.subject_id, "topic_id": q.topic_id,
        "specialty": q.specialty, "source": q.source, "language": q.language, "origin": q.origin, "status": q.status,
    }
    if reveal:
        d.update(correct_key=q.correct_key, explanation=q.explanation, references=q.references)
    return d


def _exam_by_code(db: Session, code: str) -> Exam:
    exam = db.scalar(select(Exam).where(Exam.code == code, Exam.active.is_(True)))
    if not exam or not published_exam(code):
        raise HTTPException(404, "Exam not found")
    return exam


# ----------------------------------------------------------------------------- catalogue


@router.get("/exams")
def list_exams(request: Request, lang: str | None = Query(None, pattern=ACTIVE_LANGUAGE_PATTERN), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    exams = db.scalars(select(Exam).where(Exam.active.is_(True)).order_by(Exam.name)).all()
    feats = ent.user_features(db, user)
    out = []
    for e in exams:
        if not published_exam(e.code):
            continue
        n = db.scalar(select(func.count()).select_from(QuestionExam).join(Question, Question.id == QuestionExam.question_id).where(QuestionExam.exam_id == e.id, visible_filter(user), Question.language.in_(exam_languages(e.code, _exam_locale(e.code, request, db, user, lang)))))
        out.append({"id": e.id, "code": e.code, "name": e.name, "category": e.category, "region": e.region, "description": e.description, "config": e.config, "question_count": n, "accessible": "exams" in feats, "min_plan": e.min_plan})
    return {"items": out}


def _profile_language(db: Session, user: User) -> str | None:
    profile = db.get(Profile, user.id)
    return profile.language if profile else None


def _exam_locale(code: str, request: Request, db: Session, user: User, explicit: str | None = None) -> str | None:
    fallback = _profile_language(db, user)
    requested = explicit or request.headers.get("x-content-language", "").strip().lower()
    return requested if code in LOCALE_EXCLUSIVE_EXAMS and requested in ACTIVE_LANGUAGES else fallback


@router.get("/questions")
def list_questions(
    request: Request, subject_id: str | None = None, topic_id: str | None = None, exam: str | None = None, difficulty: int | None = Query(None, ge=1, le=5),
    q: str | None = None, language: str | None = Query(None, pattern=ACTIVE_LANGUAGE_PATTERN), limit: int = Query(20, le=100), offset: int = 0,
    user: User = Depends(feature_required("question_bank")), db: Session = Depends(get_db),
):
    stmt = select(Question).where(visible_filter(user))
    e = _exam_by_code(db, exam) if exam else None
    if subject_id:
        stmt = stmt.where(Question.subject_id == subject_id)
    if topic_id:
        stmt = stmt.where(Question.topic_id == topic_id)
    if difficulty:
        stmt = stmt.where(Question.difficulty == difficulty)
    lang = active_language(_profile_language(db, user))
    pool = exam_languages(e.code, _exam_locale(e.code, request, db, user, language)) if e else question_languages(lang)
    stmt = stmt.where(Question.language.in_(pool) if not language or (e and e.code in LOCALE_EXCLUSIVE_EXAMS) else Question.language == language)
    if q:
        stmt = stmt.where(Question.stem.ilike(f"%{q}%"))
    if e:
        stmt = stmt.where(Question.id.in_(select(QuestionExam.question_id).where(QuestionExam.exam_id == e.id)))
    if not e and not language and len(pool) > 1:
        stmt = select(Question).where(Question.id.in_(preferred_variant_ids(stmt, lang)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Question.created_at.desc(), Question.id).limit(limit).offset(offset)).all()
    return {"total": total, "items": [question_out(r) for r in rows]}


@router.get("/questions/{qid}")
def get_question(qid: str, user: User = Depends(feature_required("question_bank")), db: Session = Depends(get_db)):
    q = db.scalar(select(Question).where(Question.id == qid, visible_filter(user)))
    if not q:
        raise HTTPException(404, "Question not found")
    return question_out(q)


# ----------------------------------------------------------------------------- answering


class AnswerIn(BaseModel):
    selected_key: str = Field(pattern="^[A-E]$")
    time_ms: int = Field(default=0, ge=0, le=3_600_000)
    session_id: str | None = None


def _grade(db: Session, user: User, q: Question, body: AnswerIn, mode: str, sess: PracticeSession | None) -> QuestionAttempt:
    correct = body.selected_key == q.correct_key
    att = QuestionAttempt(user_id=user.id, question_id=q.id, session_id=sess.id if sess else None, selected_key=body.selected_key, is_correct=correct, time_ms=body.time_ms, mode=mode)
    db.add(att)
    prog.record_question(db, user.id, q, correct)
    return att


@router.post("/questions/{qid}/answer")
def answer_question(qid: str, body: AnswerIn, user: User = Depends(feature_required("question_bank")), db: Session = Depends(get_db)):
    q = db.get(Question, qid) if body.session_id else db.scalar(select(Question).where(Question.id == qid, visible_filter(user)))
    if not q:
        raise HTTPException(404, "Question not found")
    if not any(o["key"] == body.selected_key for o in q.options):
        raise HTTPException(422, "Selected option does not exist")
    sess = None
    mode = "practice"
    if body.session_id:
        sess = db.get(PracticeSession, body.session_id)
        if not sess or sess.user_id != user.id:
            raise HTTPException(404, "Session not found")
        if sess.finished_at:
            raise HTTPException(409, "Session already finished")
        if qid not in sess.question_ids:
            raise HTTPException(422, "Question is not part of this session")
        if sess.time_limit_s and utcnow() > sess.started_at + timedelta(seconds=sess.time_limit_s + 5):
            raise HTTPException(409, "Time is over for this session")
        if db.scalar(select(QuestionAttempt.id).where(QuestionAttempt.session_id == sess.id, QuestionAttempt.question_id == qid)):
            raise HTTPException(409, "Question already answered in this session")
        mode = sess.mode
    att = _grade(db, user, q, body, mode, sess)
    db.commit()
    if mode in ("exam", "timed"):  # answers stay hidden until the session is finished
        return {"recorded": True, "attempt_id": att.id}
    return {"recorded": True, "attempt_id": att.id, "correct": att.is_correct, "correct_key": q.correct_key, "explanation": q.explanation, "references": q.references}


# ----------------------------------------------------------------------------- sessions


class SessionIn(BaseModel):
    mode: str = Field(pattern="^(practice|exam|timed|review|adaptive)$")
    exam_code: str | None = None
    subject_id: str | None = None
    topic_id: str | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)
    count: int = Field(default=10, ge=1, le=100)
    time_limit_minutes: int | None = Field(default=None, ge=1, le=360)
    language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)
    preferred_language: str | None = Field(default=None, pattern=ACTIVE_LANGUAGE_PATTERN)


def _select_questions(db: Session, user: User, body: SessionIn, exam: Exam | None, request: Request) -> list[str]:
    stmt = select(Question).where(visible_filter(user))
    if body.subject_id:
        stmt = stmt.where(Question.subject_id == body.subject_id)
    if body.topic_id:
        stmt = stmt.where(Question.topic_id == body.topic_id)
    ordinary_practice = body.mode in ("practice", "adaptive") and not exam
    lang = active_language((body.preferred_language if ordinary_practice else None) or _profile_language(db, user))
    pool = exam_languages(exam.code, _exam_locale(exam.code, request, db, user, body.language)) if exam else question_languages(lang)
    stmt = stmt.where(Question.language.in_(pool) if not body.language or (exam and exam.code in LOCALE_EXCLUSIVE_EXAMS) else Question.language == body.language)
    if ordinary_practice and not body.language and len(pool) > 1:
        stmt = select(Question).where(Question.id.in_(preferred_variant_ids(stmt, lang)))
    if exam:
        stmt = stmt.where(Question.id.in_(select(QuestionExam.question_id).where(QuestionExam.exam_id == exam.id)))
    if body.mode == "review":
        wrong = select(QuestionAttempt.question_id).where(QuestionAttempt.user_id == user.id, QuestionAttempt.is_correct.is_(False))
        latest_ok = select(QuestionAttempt.question_id).where(QuestionAttempt.user_id == user.id, QuestionAttempt.is_correct.is_(True), QuestionAttempt.created_at > utcnow() - timedelta(days=3650))
        stmt = stmt.where(Question.id.in_(wrong))
        # prefer questions not yet re-answered correctly
        rows = list(db.scalars(stmt))
        ok = set(db.scalars(latest_ok))
        rows.sort(key=lambda r: (r.id in ok, random.random()))
        return [r.id for r in rows[: body.count]]
    rows = list(db.scalars(stmt))
    if body.difficulty and body.mode != "adaptive":
        rows = [r for r in rows if r.difficulty == body.difficulty] or rows
    if body.mode == "adaptive":
        ctx = learner_context(db, user.id)
        target = body.difficulty or recommended_difficulty(ctx["accuracy"], ctx["attempts"])
        seen = {qid: 0 for qid in db.scalars(select(QuestionAttempt.question_id).where(QuestionAttempt.user_id == user.id))}
        mastery = {t: m for t, m in db.execute(select(Progress.topic_id, Progress.mastery).where(Progress.user_id == user.id, Progress.topic_id != ""))}
        smastery = {s: m for s, m in db.execute(select(Progress.subject_id, Progress.mastery).where(Progress.user_id == user.id, Progress.topic_id == ""))}

        def score(r: Question) -> float:
            m = mastery.get(r.topic_id or "", smastery.get(r.subject_id or "", 0.5))
            # weakness dominates (repeat weak areas), novelty and matching difficulty refine, jitter keeps sessions varied
            return (0.5 if r.id not in seen else 0.0) + (1.0 - m) * 2.2 - abs(r.difficulty - target) * 0.3 + random.random() * 0.3

        rows.sort(key=score, reverse=True)
        return [r.id for r in rows[: body.count]]
    random.shuffle(rows)
    return [r.id for r in rows[: body.count]]


@router.post("/practice/sessions", status_code=201)
def create_session(body: SessionIn, request: Request, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.mode in ("exam", "timed") or body.exam_code:
        ent.require_feature(db, user, "exams")
    elif body.mode in ("adaptive", "review"):
        ent.require_feature(db, user, "mcq")
    else:
        ent.require_feature(db, user, "question_bank")
    exam = _exam_by_code(db, body.exam_code) if body.exam_code else None
    ids = _select_questions(db, user, body, exam, request)
    if not ids:
        raise HTTPException(404, "No questions match these filters" + (" (nothing to review yet)" if body.mode == "review" else ""))
    limit = None
    if body.mode in ("exam", "timed"):
        minutes = body.time_limit_minutes or (round(len(ids) * (exam.config.get("minutes", 0) / max(1, exam.config.get("question_count", 1)))) if exam and exam.config.get("minutes") else round(len(ids) * 1.5))
        limit = max(1, minutes) * 60
    sess = PracticeSession(user_id=user.id, exam_id=exam.id if exam else None, mode=body.mode, question_ids=ids, time_limit_s=limit, config=body.model_dump())
    db.add(sess)
    db.commit()
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(ids)))}
    return {"id": sess.id, "mode": sess.mode, "time_limit_s": limit, "started_at": sess.started_at, "questions": [question_out(qs[i]) for i in ids if i in qs]}


def _session_results(db: Session, sess: PracticeSession) -> dict:
    atts = {a.question_id: a for a in db.scalars(select(QuestionAttempt).where(QuestionAttempt.session_id == sess.id))}
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(sess.question_ids)))}
    items = []
    correct = 0
    for qid in sess.question_ids:
        q, a = qs.get(qid), atts.get(qid)
        if not q:
            continue
        ok = bool(a and a.is_correct)
        correct += ok
        items.append({**question_out(q, reveal=True), "selected_key": a.selected_key if a else None, "is_correct": ok, "time_ms": a.time_ms if a else 0, "answered": a is not None})
    total = len(items)
    return {"id": sess.id, "mode": sess.mode, "score": round(correct / total, 3) if total else 0.0, "correct": correct, "total": total, "answered": len(atts), "finished_at": sess.finished_at, "items": items}


@router.get("/practice/sessions")
def list_sessions(limit: int = Query(20, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PracticeSession).where(PracticeSession.user_id == user.id).order_by(PracticeSession.started_at.desc()).limit(limit)).all()
    return {"items": [{"id": s.id, "mode": s.mode, "total": len(s.question_ids), "score": s.score, "started_at": s.started_at, "finished_at": s.finished_at, "exam_id": s.exam_id} for s in rows]}


@router.get("/practice/sessions/{sid}")
def get_session(sid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sess = db.get(PracticeSession, sid)
    if not sess or sess.user_id != user.id:
        raise HTTPException(404, "Session not found")
    if sess.finished_at:
        return _session_results(db, sess)
    answered = list(db.scalars(select(QuestionAttempt.question_id).where(QuestionAttempt.session_id == sess.id)))
    qs = {q.id: q for q in db.scalars(select(Question).where(Question.id.in_(sess.question_ids)))}
    remaining = None
    if sess.time_limit_s:
        remaining = max(0, int((sess.started_at + timedelta(seconds=sess.time_limit_s) - utcnow()).total_seconds()))
    return {"id": sess.id, "mode": sess.mode, "time_limit_s": sess.time_limit_s, "remaining_s": remaining, "answered": answered, "questions": [question_out(qs[i]) for i in sess.question_ids if i in qs]}


@router.post("/practice/sessions/{sid}/finish")
def finish_session(sid: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    sess = db.get(PracticeSession, sid)
    if not sess or sess.user_id != user.id:
        raise HTTPException(404, "Session not found")
    if not sess.finished_at:
        sess.finished_at = utcnow()
        res = _session_results(db, sess)
        sess.score = res["score"]
        from app.db.models import StudySession

        elapsed = int((sess.finished_at - sess.started_at).total_seconds())
        db.add(StudySession(user_id=user.id, activity="questions", started_at=sess.started_at, duration_s=min(elapsed, 4 * 3600), note=sess.mode))
        prog.record(db, user.id, None, None, minutes=min(elapsed, 4 * 3600) // 60)
        db.commit()
    return _session_results(db, sess)


# ----------------------------------------------------------------------------- generation


class GenerateIn(BaseModel):
    topic: str = Field(default="", max_length=300)
    subject_id: str | None = None
    topic_id: str | None = None
    difficulty: int = Field(default=3, ge=1, le=5)
    count: int = Field(default=3, ge=1, le=5)
    language: str = Field(default="en", pattern=ACTIVE_LANGUAGE_PATTERN)
    exam_code: str | None = None


@router.post("/mcq/generate", status_code=201)
def generate(body: GenerateIn, user: User = Depends(feature_required("mcq_generate")), db: Session = Depends(get_db)):
    label = topic_label(db, body.subject_id, body.topic_id, body.topic)
    ent.consume_quota(db, user, "ai_generate", body.count)
    exam_name = ""
    if body.exam_code:
        exam_name = _exam_by_code(db, body.exam_code).name
    res = generate_questions(db, user.id, topic_text=label, subject_id=body.subject_id, topic_id=body.topic_id, difficulty=body.difficulty, count=body.count, language=body.language, exam_name=exam_name)
    if not res["created"] and res.get("error"):
        ent.release_quota(db, user, "ai_generate", body.count)  # the model failed: nothing was produced, so nothing is spent
    return {
        "created": [{**question_out(q, reveal=True), "validation": q.validation} for q in res["created"]],
        "rejected": res["rejected"], "sources": res["sources"], "error": res.get("error"),
    }


__all__ = ["router", "Subject", "Topic"]
