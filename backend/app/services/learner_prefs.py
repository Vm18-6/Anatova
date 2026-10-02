"""The learner's explanation preferences, stored in `Profile.preferences` (JSON, no migration needed).

Only the keys and enumerated values below are accepted. They are choices, never free text: a preference becomes prompt text only through
the fixed sentences in `app.ai.prompts.TEACHING_GUIDANCE`, so nothing a user types can reach the privileged system prompt.
"""

from __future__ import annotations

ENUM_PREFS: dict[str, tuple[str, ...]] = {
    "answer_depth": ("quick", "exam", "deep"),  # consumed by the answer engine (see ai/answer_engine/orchestrator.py)
    "tone": ("friendly", "professional", "socratic"),
}
BOOL_PREFS = ("analogies", "mnemonics", "clinical_examples", "check_understanding", "voice", "onboarded")
TEACHING_KEYS = ("answer_depth", "tone", "analogies", "mnemonics", "clinical_examples", "check_understanding")


def validate_preferences(raw: dict) -> dict:
    """Return a cleaned copy of a submitted preferences patch, or raise ValueError naming the first problem."""
    out: dict = {}
    for key, value in raw.items():
        if key in ENUM_PREFS:
            if value is None:  # null clears the preference
                out[key] = None
            elif value in ENUM_PREFS[key]:
                out[key] = value
            else:
                raise ValueError(f"Invalid value for '{key}'")
        elif key in BOOL_PREFS:
            if not isinstance(value, bool):
                raise ValueError(f"'{key}' must be true or false")
            out[key] = value
        else:
            raise ValueError(f"Unknown preference '{key}'")
    return out


def teaching_prefs(preferences: dict | None) -> dict:
    """The valid explanation preferences stored on a profile (anything unknown or malformed is ignored)."""
    prefs = preferences or {}
    out: dict = {}
    for key in TEACHING_KEYS:
        value = prefs.get(key)
        if key in ENUM_PREFS and value in ENUM_PREFS[key]:
            out[key] = value
        elif key in BOOL_PREFS and value is True:
            out[key] = True
    return out
