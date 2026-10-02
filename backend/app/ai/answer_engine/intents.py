"""Medical intent classifier: maps a user request to an answer mode.

Deliberately rule-based (no model call): it is instant, free, deterministic and testable without any language model, and it
works for the four supported languages (en, ar, ru, de). Explicit user mode selection always wins over classification.
The classifier never returns a mode the registry cannot serve; anything uncertain falls back to `general_medical_question`,
which keeps the platform's original, template-free answer behaviour.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

INTENTS = (
    "disease_explanation", "pharmacology", "clinical_case", "emergency", "oral_exam", "osce",
    "lab_interpretation", "evidence_based_medicine", "mind_map", "active_recall", "general_medical_question",
)
GENERAL = "general_medical_question"

# user-facing mode ids (the selector) -> intent. "auto" means: classify.
MODE_TO_INTENT = {
    "disease": "disease_explanation", "pharmacology": "pharmacology", "clinical_case": "clinical_case", "emergency": "emergency",
    "oral_exam": "oral_exam", "osce": "osce", "lab_interpretation": "lab_interpretation", "evidence_based_medicine": "evidence_based_medicine",
    "mind_map": "mind_map", "active_recall": "active_recall",
}
MODES = ("auto", *MODE_TO_INTENT)

# When two intents tie, the more specific *format/task* wins over the broader content intents.
_PRIORITY = ("osce", "active_recall", "mind_map", "oral_exam", "evidence_based_medicine", "emergency", "clinical_case", "lab_interpretation", "pharmacology", "disease_explanation")
MIN_SCORE = 2  # below this the request is treated as a general question

_UNITS = r"(?:mg/dl|mmol/l|g/dl|g/l|µmol/l|umol/l|meq/l|mmhg|kpa|iu/l|u/l|ng/ml|pg/ml|µg/l|ug/l|mg/l|µl|x ?10\^?\d+|10\^\d+)"

# (regex, weight). Patterns are matched against the lower-cased question; non-Latin scripts have no word boundaries.
_RULES: dict[str, list[tuple[str, int]]] = {
    "osce": [
        (r"\bosce\b|оске|осce|اوسكي|أوسكي", 4),
        (r"\b(standardi[sz]ed|simulated) patient\b|simulate (a |the )?patient|play the patient|role-?play (a |the )?patient", 3),
        (r"\bstation (checklist|instructions)\b|history[- ]taking station|examination station|marking (checklist|scheme)", 3),
        (r"стандартизированн\w+ пациент|станци\w+ (оске|обследован)|محطة|مريض (محاكى|موحد)|simulationspatient|prüfungsstation", 3),
    ],
    "active_recall": [
        (r"\bflash ?cards?\b|\b(?:quiz me|test me|test my knowledge)\b|\bpractice questions?\b|\bquestion bank\b|\bspaced[- ]repetition\b|\bmcqs?\b|multiple[- ]choice|single[- ]best[- ]answer|\bsba\b", 4),
        (r"active recall|self[- ]test|exam questions? (on|about)", 3),
        (r"карточк|флеш|проверь меня|протестируй меня|тестов\w+ вопрос|вопросы для (самопроверки|повторения)|بطاقات (تعليمية|مراجعة)|اختبرني|أسئلة (اختيار|متعددة|مراجعة)|karteikarten|prüf mich|multiple-?choice|übungsfragen", 4),
    ],
    "mind_map": [
        (r"mind ?map|concept map|flow ?chart|decision tree|diagnostic algorithm|treatment (pathway|algorithm)|comparison table|compare .* in a table|summary table|\bdiagram\b", 4),
        (r"ментальн\w+ карт|интеллект-карт|блок-схем|схем\w+ (алгоритм|лечен|диагност)|сравнительн\w+ таблиц|алгоритм (диагностики|лечения)|خريطة ذهنية|مخطط (انسيابي|توضيحي)|خوارزمية|جدول (مقارنة|مقارن)|mindmap|flussdiagramm|algorithmus|vergleichstabelle|übersichtstabelle", 4),
    ],
    "oral_exam": [
        (r"oral (exam|examination)|\bviva\b|examiner (asks|will ask|questions)|how (do|should) i answer (this )?in (the|my) (exam|oral)|exam answer", 4),
        (r"устн\w+ экзамен|экзаменатор|ответ на экзамене|билет|امتحان شفه\w+|شفوي|ممتحن|mündliche prüfung|prüfer|prüfungsantwort", 4),
    ],
    "evidence_based_medicine": [
        (r"meta-?analys[ie]s|systematic review|cochrane|\brcts?\b|randomi[sz]ed|\bpico\b|critical(ly)? apprais|evidence (for|of|that|base|quality|level)|level of evidence|latest evidence|current evidence|number needed to|\bnnt\b|confidence interval|hazard ratio|risk of bias|(what|which) (do )?(the )?(trials?|studies) (show|say)|publication", 4),
        (r"\btrials?\b|\bguideline recommends?\b|\bevidence\b|\bstudies (show|suggest|found)\b", 2),
        (r"доказательн\w+|мета-?анализ|систематическ\w+ обзор|рандомизирован|уровень доказательств|исследовани\w+ показ|دليل علمي|مستوى (الدليل|الأدلة)|تحليل تلوي|مراجعة منهجية|تجربة (سريرية )?عشوائية|دراسات|evidenz|metaanalyse|meta-analyse|systematische übersicht|randomisiert|studienlage|studien?", 4),
    ],
    "emergency": [
        (r"cardiac arrest|\bacls\b|\babcde\b|resuscitation|\bcpr\b|status epilepticus|tension pneumothorax|massive (haemorrhage|hemorrhage|transfusion)|airway (obstruction|management)|anaphylactic shock|septic shock|\bstemi\b|acute (stroke|abdomen)|emergency (management|department|presentation|treatment)|immediate management|life[- ]threatening|resus", 4),
        (r"\bemergen\w+|\bsepsis\b|\bshock\b|\bunconscious\b|not breathing|\banaphylaxis\b|\bstroke\b|overdose", 1),
        (r"неотложн\w+|реанимац|остановк\w+ (сердца|дыхания)|сердечно-легочн|экстренн\w+|анафилактическ\w+ шок|септическ\w+ шок|طوارئ|إنعاش|سكتة قلبية|توقف القلب|صدمة (إنتانية|تأقية)|notfall|reanimation|herzstillstand|herz-kreislauf-stillstand|anaphylaktischer schock|schockraum", 4),
    ],
    "clinical_case": [
        (r"\b\d{1,3}[- ]?(?:year|yr)s?[- ]?old\b|\b\d{1,3}\s?(?:yo|y/o|yom|yof)\b|\bpresents? (to|with)\b|\bpresented (to|with)\b|\bbrought (in )?(to|by)\b|\badmitted (with|to|for)\b|\bcomplain(s|ing)? of\b|\bon examination\b|\bo/e\b|\bvitals?:", 3),
        (r"most likely diagnosis|what (is|would be) the (next|best next) step|differential for this (patient|case)|solve (this|the) case|work ?up (this|the) (patient|case)|clinical (case|vignette|scenario)", 3),
        (r"\b\d{1,3}[- ]?лет(ний|няя)?\b|\bпоступил[аи]?\b|\bобратил(ся|ась)\b|жалуется|предъявляет жалобы|клинический (случай|пример)|наиболее вероятный диагноз|مريض(ة)? (عمره|عمرها|يبلغ)|\b\d{1,3} (سنة|عاما|عامًا)|يشكو|حالة سريرية|التشخيص الأرجح|\b\d{1,3}[- ]?jährig|patient(in)? (wird|stellt sich)|klagt über|fallbeispiel|wahrscheinlichste diagnose", 3),
    ],
    "lab_interpretation": [
        (rf"\b\d+(?:[.,]\d+)?\s?{_UNITS}", 2),
        (r"interpret(ation)? (of )?(the |these |my )?(lab|blood|result|cbc|abg|urine)|lab (results?|values?|findings?)|\blabs\b|blood (test|results?|work)|reference range|\bcbc\b|\bfbc\b|full blood count|\blfts?\b|liver function|renal function|\bu&e\b|\bu ?and ?e\b|\babg\b|blood gas|\bhba1c\b|\bcrp\b|\besr\b|\begfr\b|creatinine|urinalysis|urine (dip|analysis)|\bferritin\b|\btsh\b|troponin|electrolytes?|\bcsf\b|culture (and|&) sensitivity|\binr\b", 2),
        (r"анализ\w* (крови|мочи)|референтн\w+|показател\w+ (крови|анализ)|расшифруй|интерпретац\w+ анализ|\bоак\b|\bбхак\b|\bкщс\b|تحليل (الدم|البول)|نتائج (التحاليل|المختبر)|تفسير (التحاليل|النتائج)|قيم (المختبر|الدم)|blutwerte|laborwerte|laborbefund|referenzbereich|blutbild|urinstatus|blutgasanalyse|befund interpret", 3),
    ],
    "pharmacology": [
        (r"mechanism of action|\bmoa\b|contraindicat|adverse (effects?|reactions?|events?)|side[- ]effects?|drug interactions?|pharmacokinetic|pharmacodynamic|\bdosage\b|\bdosing\b|\bdose of\b|renal (dose|adjustment)|therapeutic (index|drug monitoring)|\bantibiotics?\b|antimicrobial|antibacterial|antifungal|antiviral|spectrum of activity|bactericidal|bacteriostatic|resistance mechanism|drug class|\bdrugs? (for|used)\b|\bmedication\b|pharmacolog", 3),
        (r"\b\w{3,}(?:cillin|mycin|micin|floxacin|azole|pril|sartan|olol|statin|gliptin|gliflozin|zepam|prazole|dipine|thiazide|cycline|penem|vir|mab|parin|xaban|tidine)\b", 2),
        (r"механизм действия|противопоказан|побочн\w+|лекарственн\w+ взаимодейств|фармакокинетик|фармакодинамик|дозировк|антибиотик|антибактериальн|препарат|آلية (عمل|تأثير)|موانع (الاستعمال|الاستخدام)|آثار جانبية|تداخلات دوائية|حرائك دوائية|جرعة|مضاد(ات)? (حيوي|الميكروبات)|دواء|أدوية|wirkmechanismus|kontraindikation|nebenwirkung\w*|wechselwirkung\w*|pharmakokinetik|dosierung|antibiotik\w*|medikament\w*|wirkstoff", 3),
    ],
    "disease_explanation": [
        (r"pathophysiolog|patho[- ]?genesis|aetiolog|etiolog|clinical (features|presentation|picture)|signs and symptoms|symptoms of|causes of|risk factors|classification of|complications of|prognosis|epidemiolog|overview of|explain .{0,40}(disease|syndrome|disorder|condition)|what (is|are) (a |an |the )?[\w\- ]{3,40}\??$", 2),
        (r"\b(treatment|management|diagnosis|differential diagnosis|investigations?) (of|for)\b|\bdefine\b|\bdefinition of\b|high[- ]yield", 1),
        (r"патогенез|этиолог|клиническ\w+ (картин|проявлен)|симптом\w+|причин\w+|факторы риска|классификац|осложнени\w+|прогноз|что такое|расскажи о|объясни\w* (болезнь|синдром)|ما (هو|هي) |أعراض|أسباب|عوامل الخطر|مضاعفات|فيزيولوجيا مرضية|آلية حدوث|التصنيف|شرح (مرض|متلازمة)|pathophysiologie|ätiologie|symptome\b|ursachen|risikofaktoren|komplikationen|prognose|was ist (ein|eine|der|die|das)?|erkläre\w* .*(krankheit|syndrom|erkrankung)", 2),
    ],
}
_COMPILED = {k: [(re.compile(p, re.I | re.M), w) for p, w in v] for k, v in _RULES.items()}


@dataclass
class IntentResult:
    intent: str
    secondary: list[str] = field(default_factory=list)
    scores: dict[str, int] = field(default_factory=dict)
    confidence: float = 0.0
    source: str = "auto"  # auto | explicit

    @property
    def mixed(self) -> bool:
        return bool(self.secondary)


def _score(text: str) -> dict[str, int]:
    scores: dict[str, int] = {}
    for intent, rules in _COMPILED.items():
        total = 0
        for rx, weight in rules:
            if rx.search(text):
                total += weight
        if total:
            scores[intent] = total
    return scores


def classify(question: str, *, mode: str | None = None) -> IntentResult:
    """Return the intent for `question`. `mode` (a selector id) overrides the classification entirely."""
    if mode and mode != "auto":
        if mode not in MODE_TO_INTENT:
            raise ValueError(f"unknown answer mode: {mode}")
        return IntentResult(MODE_TO_INTENT[mode], source="explicit", confidence=1.0)
    text = question.strip().lower()[:4000]
    scores = _score(text)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], _PRIORITY.index(kv[0])))
    if not ranked or ranked[0][1] < MIN_SCORE:
        return IntentResult(GENERAL, scores=scores)
    top, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0
    # mixed request: another intent scores at least 70% of the winner (and clears the threshold) -> serve both, at most one extra
    secondary = [i for i, s in ranked[1:2] if s >= MIN_SCORE and s >= 0.7 * top_score]
    return IntentResult(top, secondary=secondary, scores=scores, confidence=round(top_score / (top_score + second_score + 1), 2))
