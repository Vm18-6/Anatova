"""SM-2 style spaced repetition scheduler (ratings: 1 again, 2 hard, 3 good, 4 easy)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

MIN_EASE = 1.3


@dataclass
class SrsState:
    ease: float = 2.5
    interval_days: int = 0
    repetitions: int = 0
    lapses: int = 0


def schedule(state: SrsState, rating: int, now: datetime) -> tuple[SrsState, datetime]:
    if rating not in (1, 2, 3, 4):
        raise ValueError("rating must be 1..4")
    s = SrsState(state.ease, state.interval_days, state.repetitions, state.lapses)
    if rating == 1:  # again: relearn within the session/day
        s.repetitions = 0
        s.lapses += 1
        s.ease = max(MIN_EASE, s.ease - 0.20)
        s.interval_days = 0
        return s, now + timedelta(minutes=10)
    if s.repetitions == 0:
        s.interval_days = 1 if rating < 4 else 3
    elif s.repetitions == 1:
        s.interval_days = 3 if rating == 2 else 6 if rating == 3 else 8
    else:
        factor = {2: 1.2, 3: s.ease, 4: s.ease * 1.3}[rating]
        s.interval_days = max(s.interval_days + 1, round(s.interval_days * factor))
    s.repetitions += 1
    s.ease = max(MIN_EASE, s.ease + {2: -0.15, 3: 0.0, 4: 0.15}[rating])
    return s, now + timedelta(days=s.interval_days)
