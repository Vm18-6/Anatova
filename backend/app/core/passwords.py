"""Password policy. Kept free of any import from app.core.config so the start-up validator (which runs while config is still being
imported) can use it without a circular import."""

from __future__ import annotations

import re

PASSWORD_MIN_LEN = 10


def validate_password_strength(password: str) -> str | None:
    if len(password) < PASSWORD_MIN_LEN:
        return f"Password must be at least {PASSWORD_MIN_LEN} characters."
    if len(password) > 256:
        return "Password is too long."
    classes = sum(bool(re.search(p, password)) for p in (r"[a-z]", r"[A-Z]", r"\d", r"[^\w\s]"))
    if classes < 3:
        return "Password must contain at least three of: lowercase, uppercase, digit, symbol."
    return None
