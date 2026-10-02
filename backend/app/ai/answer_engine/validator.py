"""Deterministic safety/quality checks on a finished answer.

These are cheap rule-based backstops, NOT proof of medical correctness: a language model reviewing its own text proves nothing,
so nothing here calls a model. The checks catch the specific failure modes the prompt rules forbid (uncited doses, unsupported
contraindication claims, evidence answers with no retrieved evidence) and either record a warning or append a short, localized
notice to the answer. Anything that needs clinical judgement stays with the retrieved sources and the learner's own verification.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_MARKER = re.compile(r"\[S\d+\]", re.I)
# a numeric dose: amount + unit (+ optional per-kg / per-day etc.)
_DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s?(?:mg|mcg|µg|ug|g|ml|mL|units?|IU|mmol|mEq)(?:\s?/\s?(?:kg|m2|m²|day|d|dose|h|hr|min|hour))?\b", re.I)
_CONTRA = re.compile(r"absolutely contraindicated|is contraindicated (in|for|with)|are contraindicated (in|for|with)|\bcontraindicated\b.{0,30}\b(in|for|with)\b|противопоказан\w* (при|в|к)|абсолютно противопоказан|موانع الاستعمال|ممنوع (في|عند)|kontraindiziert (bei|in)", re.I)
_SENTENCE = re.compile(r"(?<=[.!?؟])\s+|\n+")

NOTICES = {
    "uncited_dose": {
        "en": "_Doses and numeric dosing above are not taken from a retrieved source - confirm them in the national formulary or the product label before any clinical use._",
        "ar": "_الجرعات والأرقام الدوائية أعلاه ليست مأخوذة من مصدر مسترجع - يجب التأكد منها في الدستور الدوائي الوطني أو نشرة المنتج قبل أي استخدام سريري._",
        "ru": "_Дозы и числовые режимы дозирования выше не взяты из найденного источника - перед клиническим применением проверьте их в национальном формуляре или инструкции к препарату._",
        "de": "_Die Dosierungen oben stammen nicht aus einer abgerufenen Quelle - bitte vor jeder klinischen Anwendung im nationalen Formularium oder in der Fachinformation prüfen._",
    },
    "uncited_contraindication": {
        "en": "_Contraindication statements above are not backed by a retrieved source; treat them as unverified and check the product label or guideline._",
        "ar": "_عبارات موانع الاستعمال أعلاه غير مدعومة بمصدر مسترجع؛ اعتبرها غير مؤكدة وراجع نشرة المنتج أو الإرشادات._",
        "ru": "_Утверждения о противопоказаниях выше не подтверждены найденным источником; считайте их непроверенными и сверьтесь с инструкцией или рекомендациями._",
        "de": "_Die Aussagen zu Kontraindikationen oben sind nicht durch eine abgerufene Quelle belegt; bitte als ungeprüft behandeln und Fachinformation bzw. Leitlinie prüfen._",
    },
    "evidence_unverified": {
        "en": "_Current evidence could not be verified: no matching source was retrieved, so the content above is general knowledge, not a literature-backed summary. Check PubMed or a current guideline before relying on it._",
        "ar": "_تعذّر التحقق من الأدلة الحالية: لم يتم استرجاع أي مصدر مطابق، لذا فالمحتوى أعلاه معرفة عامة وليس ملخصاً مدعوماً بالأدبيات. راجع PubMed أو إرشادات حديثة قبل الاعتماد عليه._",
        "ru": "_Актуальные данные не удалось проверить: подходящий источник не найден, поэтому текст выше - общие знания, а не обзор литературы. Проверьте PubMed или действующие рекомендации._",
        "de": "_Die aktuelle Evidenz konnte nicht verifiziert werden: Es wurde keine passende Quelle abgerufen, der Text oben ist daher Allgemeinwissen und keine literaturbasierte Zusammenfassung. Bitte PubMed oder aktuelle Leitlinien prüfen._",
    },
}


@dataclass
class QualityReport:
    warnings: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)  # keys of NOTICES to append, in order

    def to_meta(self) -> dict:
        return {"warnings": self.warnings}

    def notice_text(self, language: str) -> str:
        return "\n\n".join(NOTICES[k].get(language, NOTICES[k]["en"]) for k in self.notices)


def _uncited(answer: str, pattern: re.Pattern) -> list[str]:
    out = []
    for s in _SENTENCE.split(answer):
        if pattern.search(s) and not _MARKER.search(s):
            out.append(s.strip()[:160])
    return out


def validate_answer(answer: str, *, intent: str, has_sources: bool) -> QualityReport:
    """Check `answer` (already citation-validated: markers that survive are real). Pure function; no I/O, no model."""
    rep = QualityReport()
    if not answer.strip():
        return rep
    if _uncited(answer, _DOSE):
        rep.warnings.append("uncited_dose")
        rep.notices.append("uncited_dose")
    if _uncited(answer, _CONTRA):
        rep.warnings.append("uncited_contraindication")
        rep.notices.append("uncited_contraindication")
    if intent == "evidence_based_medicine" and not has_sources:
        rep.warnings.append("evidence_unverified")
        rep.notices.append("evidence_unverified")
    return rep
