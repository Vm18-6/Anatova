"""The starting content of the public roadmap (what is done, what is planned). Inserted once, when the table is empty; afterwards administrators own it."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.db.models import RoadmapItem

# (status, kind, title, description)
DEFAULTS: list[tuple[str, str, str, str]] = [
    ("done", "feature", "Sign in with Google and e-mail confirmation", "Create an account with Google or with an e-mail address; the address is confirmed by a link."),
    ("done", "feature", "Four languages everywhere", "Interface, study material, answers and the admin console in English, Arabic, Russian and German."),
    ("done", "feature", "Privacy policy, terms of use and account deletion", "Both texts in four languages, and you can delete your account and everything you created."),
    ("done", "feature", "Interactive lessons with the official wording", "Every statement shows the sentence of the official recommendation it comes from. First lesson: acute coronary syndrome without ST elevation."),
    ("done", "fix", "Answers follow your language", "A question asked in Russian is answered in Russian, with Russian headings."),
    ("planned", "feature", "More interactive lessons", "ST-elevation myocardial infarction, heart failure, pneumonia and more, each from an official recommendation."),
    ("planned", "improvement", "Review by physicians", "Lessons and their translations checked by doctors, then marked as reviewed."),
    ("planned", "improvement", "Lesson progress saved per learner", "Your answers and score in a lesson are kept, and you can continue where you stopped."),
    ("planned", "feature", "Explanation videos from trusted sources", "Short videos chosen from reliable channels, next to the lesson they explain."),
    ("planned", "feature", "Flashcards from lesson questions", "Review the questions you missed with spaced repetition."),
]


def ensure_defaults(db: Session) -> int:
    if db.scalar(select(func.count()).select_from(RoadmapItem)):
        return 0
    now = utcnow()
    for i, (status, kind, title, description) in enumerate(DEFAULTS):
        db.add(RoadmapItem(title=title, description=description, status=status, kind=kind, sort_order=i, done_at=now if status == "done" else None))
    db.commit()
    return len(DEFAULTS)
