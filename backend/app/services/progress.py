"""Progress tracking: incremental aggregation per subject/topic and dashboard analytics."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.db.models import (
    CaseAttempt,
    ClinicalCase,
    Flashcard,
    FlashcardReview,
    Goal,
    OSCEAttempt,
    Profile,
    Progress,
    Question,
    QuestionAttempt,
    StudyPlan,
    StudyPlanTask,
    StudySession,
    Subject,
)


def _row(db: Session, user_id: str, subject_id: str | None, topic_id: str | None) -> Progress:
    sid, tid = subject_id or "", topic_id or ""
    row = db.scalar(select(Progress).where(Progress.user_id == user_id, Progress.subject_id == sid, Progress.topic_id == tid))
    if not row:
        row = Progress(user_id=user_id, subject_id=sid, topic_id=tid)
        db.add(row)
        db.flush()
    return row


def _mastery(row: Progress) -> float:
    """Beta-smoothed accuracy, lightly boosted by breadth of activity (0..1)."""
    q = (row.questions_correct + 2) / (row.questions_answered + 4)
    activity = min(1.0, (row.cards_reviewed + 5 * row.cases_completed + 5 * row.osce_completed) / 60)
    return round(min(1.0, 0.85 * q + 0.15 * activity) if row.questions_answered else 0.15 * activity, 4)


def record(db: Session, user_id: str, subject_id: str | None, topic_id: str | None, **inc: int) -> None:
    """Increment counters on both the subject-level row and the topic-level row."""
    scopes = [(subject_id, None)]
    if topic_id:
        scopes.append((subject_id, topic_id))
    for sid, tid in scopes:
        row = _row(db, user_id, sid, tid)
        for k, v in inc.items():
            setattr(row, k, (getattr(row, k) or 0) + v)
        row.mastery = _mastery(row)
    db.flush()


def record_question(db: Session, user_id: str, q: Question, correct: bool) -> None:
    record(db, user_id, q.subject_id, q.topic_id, questions_answered=1, questions_correct=1 if correct else 0)


# ---------------------------------------------------------------------------------------- analytics


def _day_start(d: date) -> datetime:
    return datetime.combine(d, time.min).replace(tzinfo=utcnow().tzinfo)


def dashboard(db: Session, user_id: str, days: int = 30, tz_offset_minutes: int = 0) -> dict:
    """`tz_offset_minutes` = the client's offset from UTC (minutes east); days are bucketed in the user's local calendar."""
    offset = timedelta(minutes=max(-840, min(840, tz_offset_minutes)))
    today = (utcnow() + offset).date()
    start = today - timedelta(days=days - 1)
    since = _day_start(start) - offset - timedelta(days=1)  # generous lower bound; exact bucketing happens below

    def local_day(ts: datetime) -> str:
        return str((ts + offset).date())

    q_by_day: dict[str, tuple[int, int]] = {}
    for created, ok in db.execute(select(QuestionAttempt.created_at, QuestionAttempt.is_correct).where(QuestionAttempt.user_id == user_id, QuestionAttempt.created_at >= since)):
        n, c = q_by_day.get(local_day(created), (0, 0))
        q_by_day[local_day(created)] = (n + 1, c + (1 if ok else 0))
    total_q, total_c = db.execute(
        select(func.count(), func.coalesce(func.sum(case((QuestionAttempt.is_correct.is_(True), 1), else_=0)), 0)).where(QuestionAttempt.user_id == user_id)
    ).one()

    m_by_day: dict[str, int] = {}
    for started, secs in db.execute(select(StudySession.started_at, StudySession.duration_s).where(StudySession.user_id == user_id, StudySession.started_at >= since)):
        m_by_day[local_day(started)] = m_by_day.get(local_day(started), 0) + int(secs) // 60
    total_minutes = (db.scalar(select(func.coalesce(func.sum(StudySession.duration_s), 0)).where(StudySession.user_id == user_id)) or 0) // 60

    c_by_day: dict[str, int] = {}
    for (reviewed,) in db.execute(select(FlashcardReview.reviewed_at).where(FlashcardReview.user_id == user_id, FlashcardReview.reviewed_at >= since)):
        c_by_day[local_day(reviewed)] = c_by_day.get(local_day(reviewed), 0) + 1

    timeline = []
    for i in range(days):
        d = str(start + timedelta(days=i))
        n, c = q_by_day.get(d, (0, 0))
        timeline.append({"date": d, "questions": n, "correct": c, "accuracy": round(c / n, 3) if n else None, "minutes": m_by_day.get(d, 0), "cards": c_by_day.get(d, 0)})

    # streak (consecutive days with any activity ending today or yesterday)
    active_days = {t["date"] for t in timeline if t["questions"] or t["minutes"] or t["cards"]}
    streak, cursor = 0, today if str(today) in active_days else today - timedelta(days=1)
    while str(cursor) in active_days:
        streak += 1
        cursor -= timedelta(days=1)

    # subjects
    subj_rows = db.execute(
        select(Subject.id, Subject.name, Subject.slug, func.sum(Progress.questions_answered), func.sum(Progress.questions_correct), func.sum(Progress.cards_reviewed), func.sum(Progress.minutes), func.max(Progress.mastery))
        .join(Progress, Progress.subject_id == Subject.id)
        .where(Progress.user_id == user_id, Progress.topic_id == "")
        .group_by(Subject.id, Subject.name, Subject.slug)
    ).all()
    subjects = []
    for sid, name, slug, a, c, cr, mn, mastery in subj_rows:
        a, c = int(a or 0), int(c or 0)
        subjects.append({"subject_id": sid, "name": name, "slug": slug, "answered": a, "correct": c, "accuracy": round(c / a, 3) if a else None, "cards": int(cr or 0), "minutes": int(mn or 0), "mastery": float(mastery or 0)})
    subjects.sort(key=lambda s: s["mastery"])

    topic_rows = db.execute(
        select(Progress.topic_id, Progress.questions_answered, Progress.questions_correct, Progress.mastery).where(Progress.user_id == user_id, Progress.topic_id != "", Progress.questions_answered >= 3)
    ).all()
    from app.db.models import Topic

    tnames = {t.id: (t.name, t.subject_id) for t in db.scalars(select(Topic).where(Topic.id.in_([r[0] for r in topic_rows])))} if topic_rows else {}
    weak_topics = sorted(
        ({"topic_id": tid, "name": tnames[tid][0], "answered": a, "accuracy": round(c / a, 3), "mastery": m} for tid, a, c, m in topic_rows if tid in tnames and a and c / a < 0.65),
        key=lambda x: x["accuracy"],
    )[:8]

    cases_done = db.scalar(select(func.count()).select_from(CaseAttempt).where(CaseAttempt.user_id == user_id, CaseAttempt.status == "completed")) or 0
    avg_case = db.scalar(select(func.avg(CaseAttempt.score)).where(CaseAttempt.user_id == user_id, CaseAttempt.status == "completed"))
    osce_done = db.scalar(select(func.count()).select_from(OSCEAttempt).where(OSCEAttempt.user_id == user_id, OSCEAttempt.status == "completed")) or 0
    avg_osce = db.scalar(select(func.avg(OSCEAttempt.score)).where(OSCEAttempt.user_id == user_id, OSCEAttempt.status == "completed"))
    cards_total = db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user_id)) or 0
    cards_due = db.scalar(select(func.count()).select_from(Flashcard).where(Flashcard.user_id == user_id, Flashcard.due_at <= utcnow())) or 0
    reviews_total = db.scalar(select(func.count()).select_from(FlashcardReview).where(FlashcardReview.user_id == user_id)) or 0

    goals = []
    for g in db.scalars(select(Goal).where(Goal.user_id == user_id, Goal.active.is_(True))):
        window_start = _day_start(today if g.period == "daily" else today - timedelta(days=today.weekday())) - offset
        current = _goal_progress(db, user_id, g.kind, window_start)
        goals.append({"id": g.id, "kind": g.kind, "period": g.period, "target": g.target, "current": current, "achieved": current >= g.target})

    profile = db.get(Profile, user_id)
    plan = db.scalar(select(StudyPlan).where(StudyPlan.user_id == user_id, StudyPlan.status == "active").order_by(StudyPlan.created_at.desc()))
    today_tasks = []
    if plan:
        today_tasks = [{"id": t.id, "kind": t.kind, "title": t.title, "minutes": t.minutes, "target_count": t.target_count, "done": t.done} for t in db.scalars(select(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id, StudyPlanTask.day == today))]

    return {
        "totals": {
            "questions": int(total_q), "correct": int(total_c), "accuracy": round(total_c / total_q, 3) if total_q else None, "minutes": int(total_minutes),
            "cards_total": cards_total, "cards_due": cards_due, "card_reviews": reviews_total, "cases_completed": cases_done, "avg_case_score": round(avg_case, 3) if avg_case is not None else None,
            "osce_completed": osce_done, "avg_osce_score": round(avg_osce, 3) if avg_osce is not None else None, "streak_days": streak,
        },
        "timeline": timeline,
        "subjects": subjects,
        "weak_topics": weak_topics,
        "goals": goals,
        "today": {"tasks": today_tasks, "daily_goal_minutes": profile.daily_goal_minutes if profile else 60, "minutes_today": m_by_day.get(str(today), 0)},
        "exam": {"name": profile.target_exam if profile else "", "date": profile.exam_date.isoformat() if profile and profile.exam_date else None, "days_left": (profile.exam_date - today).days if profile and profile.exam_date else None},
    }


def _goal_progress(db: Session, user_id: str, kind: str, since: datetime) -> int:
    if kind == "questions":
        return db.scalar(select(func.count()).select_from(QuestionAttempt).where(QuestionAttempt.user_id == user_id, QuestionAttempt.created_at >= since)) or 0
    if kind == "minutes":
        return int((db.scalar(select(func.coalesce(func.sum(StudySession.duration_s), 0)).where(StudySession.user_id == user_id, StudySession.started_at >= since)) or 0) // 60)
    if kind == "cards":
        return db.scalar(select(func.count()).select_from(FlashcardReview).where(FlashcardReview.user_id == user_id, FlashcardReview.reviewed_at >= since)) or 0
    if kind == "cases":
        return db.scalar(select(func.count()).select_from(CaseAttempt).where(CaseAttempt.user_id == user_id, CaseAttempt.status == "completed", CaseAttempt.finished_at >= since)) or 0
    if kind == "osce":
        return db.scalar(select(func.count()).select_from(OSCEAttempt).where(OSCEAttempt.user_id == user_id, OSCEAttempt.status == "completed", OSCEAttempt.finished_at >= since)) or 0
    return 0


__all__ = ["record", "record_question", "dashboard", "ClinicalCase"]
