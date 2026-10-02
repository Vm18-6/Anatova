"""Medical Answer Engine: intent classification, versioned prompt templates, deterministic answer validation.

See docs/ANSWER_ENGINE.md. The research pipeline (app/research/engine.py) consumes an `AnswerPlan`; nothing here calls a model.
"""

from app.ai.answer_engine.intents import GENERAL, INTENTS, MODE_TO_INTENT, MODES, IntentResult, classify
from app.ai.answer_engine.orchestrator import AnswerPlan, plan_answer
from app.ai.answer_engine.registry import DEPTHS, FORMATS, PROMPT_VERSION, TEMPLATES, PromptTemplate
from app.ai.answer_engine.validator import QualityReport, validate_answer

__all__ = [
    "GENERAL", "INTENTS", "MODE_TO_INTENT", "MODES", "IntentResult", "classify", "AnswerPlan", "plan_answer", "DEPTHS", "FORMATS", "PROMPT_VERSION",
    "TEMPLATES", "PromptTemplate", "QualityReport", "validate_answer",
]
