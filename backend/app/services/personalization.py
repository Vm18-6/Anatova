"""Learner context used to personalize explanations, difficulty and recommendations."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.languages import active_language
from app.core.security import utcnow
from app.db.models import Profile, Progress, QuestionAttempt, Subject
from app.services.learner_prefs import teaching_prefs


def learner_context(db: Session, user_id: str) -> dict:
    profile = db.get(Profile, user_id)
    ctx = {
        "level": profile.level if profile else "student",
        "specialty": profile.specialty if profile else "",
        "language": active_language(profile.language if profile else None),
        "learning_style": profile.learning_style if profile else "balanced",
        "target_exam": profile.target_exam if profile else "",
        "teaching": teaching_prefs(profile.preferences if profile else None),
        "weak_subjects": [],
        "accuracy": None,
        "attempts": 0,
    }
    since = utcnow() - timedelta(days=45)
    total, correct = db.execute(
        select(func.count(), func.coalesce(func.sum(case((QuestionAttempt.is_correct.is_(True), 1), else_=0)), 0)).where(
            QuestionAttempt.user_id == user_id, QuestionAttempt.created_at >= since
        )
    ).one()
    if total:
        ctx["attempts"] = int(total)
        ctx["accuracy"] = float(correct) / float(total)
    rows = db.execute(
        select(Subject.name, func.sum(Progress.questions_answered), func.sum(Progress.questions_correct))
        .join(Subject, Subject.id == Progress.subject_id)
        .where(Progress.user_id == user_id)
        .group_by(Subject.name)
    ).all()
    weak = [(n, (c or 0) / a) for n, a, c in rows if a and a >= 5 and (c or 0) / a < 0.6]
    ctx["weak_subjects"] = [n for n, _ in sorted(weak, key=lambda x: x[1])[:5]]
    return ctx


def recommended_difficulty(accuracy: float | None, attempts: int) -> int:
    """Adaptive difficulty target (1-5) from recent accuracy."""
    if accuracy is None or attempts < 10:
        return 3
    if accuracy >= 0.85:
        return 4 if accuracy < 0.93 else 5
    if accuracy >= 0.7:
        return 3
    if accuracy >= 0.5:
        return 2
    return 1
