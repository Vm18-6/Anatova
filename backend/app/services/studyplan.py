"""Study plan generator: daily/weekly schedule, revision, question & flashcard targets, dynamic re-planning."""

from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.db.models import Progress, StudyPlan, StudyPlanTask, Subject, Topic

MIN_PER_QUESTION = 1.6
CARDS_PER_MINUTE = 2.0


def _subject_weights(db: Session, user_id: str, subjects: list[str], weak: list[str], missed_minutes: dict[str, int]) -> dict[str, float]:
    """Higher weight => more time. Combines declared weak areas, measured accuracy and previously missed study."""
    weak_l = {w.lower() for w in weak}
    perf: dict[str, float] = {}
    rows = db.execute(
        select(Subject.name, func.sum(Progress.questions_answered), func.sum(Progress.questions_correct))
        .join(Subject, Subject.id == Progress.subject_id)
        .where(Progress.user_id == user_id, Progress.topic_id == "")
        .group_by(Subject.name)
    ).all()
    for name, a, c in rows:
        if a and a >= 5:
            perf[name.lower()] = (c or 0) / a
    weights = {}
    for s in subjects:
        w = 1.0
        if s.lower() in weak_l or any(k in s.lower() for k in weak_l):
            w += 1.0
        acc = perf.get(s.lower())
        if acc is not None:
            w += max(0.0, 0.7 - acc) * 2.0  # measured weakness
            w -= 0.3 if acc > 0.85 else 0.0
        w += min(1.0, missed_minutes.get(s, 0) / 180)  # catch up on missed study
        weights[s] = max(0.4, w)
    return weights


def _topics_for(db: Session, subject_name: str) -> list[str]:
    subj = db.scalar(select(Subject).where(func.lower(Subject.name) == subject_name.lower()))
    if not subj:
        return []
    return [t.name for t in db.scalars(select(Topic).where(Topic.subject_id == subj.id).order_by(Topic.name))]


def build_tasks(
    db: Session, *, user_id: str, plan_id: str, start: date, exam_date: date, subjects: list[str], weak: list[str],
    hours_weekday: float, hours_weekend: float, missed_minutes: dict[str, int] | None = None,
) -> tuple[list[StudyPlanTask], dict]:
    days = (exam_date - start).days
    if days < 1:
        raise ValueError("The exam date must be after the start date.")
    if not subjects:
        raise ValueError("Select at least one subject.")
    weights = _subject_weights(db, user_id, subjects, weak, missed_minutes or {})
    revision_days = min(14, max(3, math.ceil(days * 0.2))) if days >= 7 else max(1, days // 2)
    content_days = days - revision_days
    topic_cursor = {s: _topics_for(db, s) for s in subjects}
    topic_idx: defaultdict[str, int] = defaultdict(int)
    deficit = {s: 0.0 for s in subjects}
    total_w = sum(weights.values())
    tasks: list[StudyPlanTask] = []
    subj_minutes: defaultdict[str, int] = defaultdict(int)
    tq = tc = 0

    def add(day: date, kind: str, subject: str, title: str, minutes: int, target: int = 0):
        nonlocal tq, tc
        if minutes <= 0 and kind != "rest":
            return
        tasks.append(StudyPlanTask(plan_id=plan_id, user_id=user_id, day=day, kind=kind, subject=subject, title=title[:200], minutes=minutes, target_count=target))
        if kind == "questions":
            tq += target
        if kind == "flashcards":
            tc += target
        if subject and kind in ("study", "revision", "questions", "mock"):
            subj_minutes[subject] += minutes

    for i in range(days):
        d = start + timedelta(days=i)
        minutes_total = int((hours_weekend if d.weekday() >= 5 else hours_weekday) * 60)
        if minutes_total <= 0:
            add(d, "rest", "", "Rest day", 0)
            continue
        in_revision = i >= content_days
        if not in_revision:
            # weekly rest/light day: 7th day of each content week gets 50% load
            if (i + 1) % 7 == 0:
                minutes_total = int(minutes_total * 0.5)
            for s in subjects:
                deficit[s] += weights[s] / total_w
            main = max(subjects, key=lambda s: deficit[s])
            deficit[main] -= 1.0
            topics = topic_cursor[main]
            topic = topics[topic_idx[main] % len(topics)] if topics else "core concepts"
            topic_idx[main] += 1
            study_m = round(minutes_total * 0.55)
            q_m = round(minutes_total * 0.30)
            f_m = minutes_total - study_m - q_m
            add(d, "study", main, f"{main}: {topic}", study_m)
            add(d, "questions", main, f"Practice questions — {main}", q_m, max(5, round(q_m / MIN_PER_QUESTION / 5) * 5))
            add(d, "flashcards", main, "Flashcard review (due cards + new)", f_m, max(10, round(f_m * CARDS_PER_MINUTE / 5) * 5))
        else:
            j = i - content_days
            ranked = sorted(subjects, key=lambda s: -weights[s])
            pair = [ranked[(2 * j) % len(ranked)], ranked[(2 * j + 1) % len(ranked)]] if len(ranked) > 1 else [ranked[0]]
            is_mock = (j % 3 == 2) or (i == days - 2 and days > 3)
            if is_mock:
                mock_m = round(minutes_total * 0.7)
                add(d, "mock", "", "Timed mock exam (mixed subjects) + error review", mock_m, max(20, round(mock_m / 1.5 / 5) * 5))
                add(d, "flashcards", "", "Flashcard review", minutes_total - mock_m, max(10, round((minutes_total - mock_m) * CARDS_PER_MINUTE / 5) * 5))
            else:
                rev_m = round(minutes_total * 0.45)
                q_m = round(minutes_total * 0.35)
                f_m = minutes_total - rev_m - q_m
                for s in pair:
                    add(d, "revision", s, f"High-yield revision: {s}", rev_m // len(pair))
                add(d, "questions", pair[0], f"Questions on weak areas — {', '.join(pair)}", q_m, max(10, round(q_m / MIN_PER_QUESTION / 5) * 5))
                add(d, "flashcards", "", "Flashcard review", f_m, max(10, round(f_m * CARDS_PER_MINUTE / 5) * 5))
    total_minutes = sum(t.minutes for t in tasks)
    weekly = defaultdict(lambda: {"minutes": 0, "questions": 0, "cards": 0})
    for t in tasks:
        wk = (t.day - start).days // 7 + 1
        weekly[wk]["minutes"] += t.minutes
        weekly[wk]["questions"] += t.target_count if t.kind in ("questions", "mock") else 0
        weekly[wk]["cards"] += t.target_count if t.kind == "flashcards" else 0
    summary = {
        "days": days, "content_days": content_days, "revision_days": revision_days, "total_hours": round(total_minutes / 60, 1), "question_target": tq, "flashcard_target": tc,
        "subject_hours": {k: round(v / 60, 1) for k, v in sorted(subj_minutes.items(), key=lambda kv: -kv[1])},
        "weights": {k: round(v, 2) for k, v in weights.items()},
        "weekly": [{"week": k, **v} for k, v in sorted(weekly.items())],
        "revision_starts": str(start + timedelta(days=content_days)),
    }
    return tasks, summary


def create_plan(db: Session, user_id: str, *, exam_name: str, exam_date: date, subjects: list[str], weak: list[str], hours_weekday: float, hours_weekend: float, exam_id: str | None = None, start: date | None = None) -> StudyPlan:
    start = start or date.today()
    for old in db.scalars(select(StudyPlan).where(StudyPlan.user_id == user_id, StudyPlan.status == "active")):
        old.status = "archived"
    plan = StudyPlan(
        user_id=user_id, exam_name=exam_name, exam_id=exam_id, exam_date=exam_date, start_date=start, hours_per_weekday=hours_weekday, hours_per_weekend_day=hours_weekend,
        subjects=subjects, weak_areas=weak, status="active",
    )
    db.add(plan)
    db.flush()
    tasks, summary = build_tasks(db, user_id=user_id, plan_id=plan.id, start=start, exam_date=exam_date, subjects=subjects, weak=weak, hours_weekday=hours_weekday, hours_weekend=hours_weekend)
    plan.summary = summary
    db.add_all(tasks)
    db.commit()
    return plan


def adjust_plan(db: Session, plan: StudyPlan, *, hours_weekday: float | None = None, hours_weekend: float | None = None, exam_date: date | None = None, weak: list[str] | None = None, subjects: list[str] | None = None) -> dict:
    """Re-plan from today: keeps history, re-distributes remaining time, and boosts subjects with missed study."""
    today = date.today()
    if hours_weekday is not None:
        plan.hours_per_weekday = hours_weekday
    if hours_weekend is not None:
        plan.hours_per_weekend_day = hours_weekend
    if exam_date:
        plan.exam_date = exam_date
    if weak is not None:
        plan.weak_areas = weak
    if subjects:
        plan.subjects = subjects
    missed_rows = db.execute(
        select(StudyPlanTask.subject, func.sum(StudyPlanTask.minutes)).where(
            StudyPlanTask.plan_id == plan.id, StudyPlanTask.day < today, StudyPlanTask.done.is_(False), StudyPlanTask.kind.in_(["study", "revision"]), StudyPlanTask.subject != ""
        ).group_by(StudyPlanTask.subject)
    ).all()
    missed = {s: int(m or 0) for s, m in missed_rows}
    missed_total = sum(missed.values())
    db.execute(delete(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id, StudyPlanTask.day >= today, StudyPlanTask.done.is_(False)))
    db.flush()
    start = max(today, plan.start_date)
    kept_done = db.scalars(select(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id, StudyPlanTask.day >= start)).all()
    if (plan.exam_date - start).days < 1:
        raise ValueError("The exam date is too close (or in the past) to plan.")
    tasks, summary = build_tasks(
        db, user_id=plan.user_id, plan_id=plan.id, start=start, exam_date=plan.exam_date, subjects=plan.subjects, weak=plan.weak_areas,
        hours_weekday=plan.hours_per_weekday, hours_weekend=plan.hours_per_weekend_day, missed_minutes=missed,
    )
    done_days = {(t.day, t.kind, t.subject) for t in kept_done}
    tasks = [t for t in tasks if (t.day, t.kind, t.subject) not in done_days]
    db.add_all(tasks)
    plan.summary = {**summary, "adjusted_at": utcnow().isoformat(), "missed_minutes_redistributed": missed_total, "missed_by_subject": missed}
    plan.version += 1
    db.commit()
    return plan.summary


def plan_out(db: Session, plan: StudyPlan, include_tasks: bool = True) -> dict:
    out = {
        "id": plan.id, "exam_name": plan.exam_name, "exam_date": plan.exam_date, "start_date": plan.start_date, "hours_per_weekday": plan.hours_per_weekday,
        "hours_per_weekend_day": plan.hours_per_weekend_day, "subjects": plan.subjects, "weak_areas": plan.weak_areas, "summary": plan.summary, "status": plan.status, "version": plan.version,
    }
    if include_tasks:
        tasks = db.scalars(select(StudyPlanTask).where(StudyPlanTask.plan_id == plan.id).order_by(StudyPlanTask.day, StudyPlanTask.kind)).all()
        out["tasks"] = [{"id": t.id, "day": t.day, "kind": t.kind, "subject": t.subject, "title": t.title, "minutes": t.minutes, "target_count": t.target_count, "done": t.done} for t in tasks]
        done = sum(1 for t in tasks if t.done and t.kind != "rest")
        out["progress"] = {"done": done, "total": sum(1 for t in tasks if t.kind != "rest")}
    return out
