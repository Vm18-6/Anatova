"""Language publishing policy. Stored content and user preferences are never deleted.

The web bundle reads VITE_LEARNER_LANGUAGES at build time; a deployment opting
out of the English/Russian/Arabic interface default must set both flags to the same values.
"""
import os
import re

SUPPORTED_LANGUAGES = ("en", "ru", "ar", "de")
_requested = set(os.getenv("ANATOVA_LEARNER_LANGUAGES", "en,ru,ar").lower().replace(" ", "").split(","))
ACTIVE_LANGUAGES = tuple(code for code in SUPPORTED_LANGUAGES if code == "en" or code in _requested)
ACTIVE_LANGUAGE_PATTERN = "^(" + "|".join(map(re.escape, ACTIVE_LANGUAGES)) + ")$"
ACUTE_CARE_EXAM = "acute-care-practice"
ESCALATION_EXAM = "acute-care-escalation"
LOCALE_EXCLUSIVE_EXAMS = frozenset({ACUTE_CARE_EXAM, ESCALATION_EXAM})
EXAM_LANGUAGES = {"german-staatsexamen": "de", "russian-accreditation": "ru"}


def active_language(value: str | None) -> str:
    return value if value in ACTIVE_LANGUAGES else "en"


def question_languages(value: str | None) -> tuple[str, ...]:
    lang = active_language(value)
    return ("en",) if lang == "en" else ("en", lang)


def exam_languages(code: str, ui_lang: str | None) -> tuple[str, ...]:
    if code in LOCALE_EXCLUSIVE_EXAMS:
        return (active_language(ui_lang),)  # paired, locale-exclusive bank
    if code in EXAM_LANGUAGES:
        return (EXAM_LANGUAGES[code],)
    if code.startswith("usmle-"):
        return ("en",)  # English source questions; answer content can be localized after grading.
    return question_languages(ui_lang)


def published_exam(code: str) -> bool:
    return EXAM_LANGUAGES.get(code, "en") in ACTIVE_LANGUAGES
