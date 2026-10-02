"""Answer orchestration: question + user choices -> AnswerPlan (what the research pipeline needs to answer in the right shape).

The plan is computed BEFORE any model call and contains only registry text and validated enum values (never the user's words), so
user content cannot leak into privileged system instructions. The research engine consumes the plan; this module has no I/O.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.ai.answer_engine import registry
from app.ai.answer_engine.intents import GENERAL, MODES, IntentResult, classify
from app.ai.answer_engine.registry import DEPTH_GUIDANCE, DEPTHS, FORMATS, PROMPT_VERSION, TEMPLATES

_HAS_NUMBER = re.compile(r"\d")
_VIGNETTE = re.compile(
    r"\b\d{1,3}[- ]?(?:year|yr)s?[- ]?old\b|\b\d{1,3}\s?(?:yo|y/o)\b|\bpresents? (to|with)\b|\bpresented (to|with)\b|\badmitted\b|\bcomplains? of\b|"
    r"\d{1,3}[- ]?лет|поступил|жалуется|\d{1,3} (سنة|عاما)|يشكو|\d{1,3}[- ]?jährig|klagt über", re.I)

# input-field name -> does the request contain it? (crude by design: it only decides whether to ask a clarifying question)
INPUT_DETECTORS = {
    "topic": lambda q: len(q.split()) >= 2,
    "drug": lambda q: bool(q.strip()),
    "patient_findings": lambda q: bool(_VIGNETTE.search(q)) or len(q.split()) >= 25,
    "lab_values": lambda q: bool(_HAS_NUMBER.search(q)),
    "scenario": lambda q: len(q.split()) >= 2,
}


@dataclass
class AnswerPlan:
    requested_mode: str
    intent: str
    secondary: list[str] = field(default_factory=list)
    template_ids: list[str] = field(default_factory=list)
    depth: str | None = None
    learning_format: str | None = None
    system_extra: str = ""
    missing_inputs: list[str] = field(default_factory=list)
    hard: bool = False
    force_live: bool = False
    confidence: float = 0.0
    source: str = "auto"
    prompt_version: str = PROMPT_VERSION

    @property
    def uses_template(self) -> bool:
        return bool(self.template_ids)

    def meta(self) -> dict:
        """Metadata persisted on the assistant message (no user text, no secrets)."""
        return {
            "requested_mode": self.requested_mode, "intent": self.intent, "secondary": self.secondary, "templates": self.template_ids, "depth": self.depth,
            "format": self.learning_format, "missing_inputs": self.missing_inputs, "confidence": self.confidence, "source": self.source, "prompt_version": self.prompt_version,
        }


def _clean(value: str | None, allowed: tuple[str, ...]) -> str | None:
    return value if value in allowed else None


def plan_answer(question: str, *, mode: str | None = None, depth: str | None = None, learning_format: str | None = None, profile_prefs: dict | None = None) -> AnswerPlan:
    """Classify the request and compose the privileged prompt extension.

    Precedence: an explicit `mode`/`depth`/`learning_format` from the user's current request beats the saved profile preference,
    which beats the default (no extra instruction). An unknown value is ignored for depth/format and rejected for mode.
    """
    if mode is not None and mode not in MODES:
        raise ValueError(f"unknown answer mode: {mode}")
    res: IntentResult = classify(question, mode=mode)
    prefs = profile_prefs or {}
    depth = _clean(depth, DEPTHS) or _clean(prefs.get("answer_depth"), DEPTHS)
    fmt = _clean(learning_format, FORMATS)

    templates = [t for t in (TEMPLATES.get(res.intent), *(TEMPLATES.get(s) for s in res.secondary)) if t]
    missing: list[str] = []
    if templates:
        q = question.strip()
        missing = [f for f in templates[0].required_fields if not INPUT_DETECTORS.get(f, lambda _q: True)(q)]

    parts: list[str] = []
    if templates:
        parts.append(registry.COMMON_RULES)
        parts.append(templates[0].render())
        for extra in templates[1:]:
            parts.append("ALSO SERVE THE SECONDARY REQUEST (add after the main answer, briefly):\n" + extra.render())
        if missing:
            parts.append("REQUIRED INPUT MISSING: " + ", ".join(missing) + ". Do not guess it - ask ONE focused clarifying question, and give only what can be said safely without it.")
    if depth:
        parts.append(DEPTH_GUIDANCE[depth])
    return AnswerPlan(
        requested_mode=mode or "auto", intent=res.intent, secondary=res.secondary, template_ids=[t.id for t in templates], depth=depth, learning_format=fmt,
        system_extra="\n\n".join(parts), missing_inputs=missing, hard=any(t.hard for t in templates), force_live=any(t.force_live for t in templates),
        confidence=res.confidence, source=res.source,
    )


__all__ = ["AnswerPlan", "plan_answer", "GENERAL", "INPUT_DETECTORS"]
