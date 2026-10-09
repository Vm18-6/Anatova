"""Prompt construction: learner personalization, language, structure and safety rules."""

from __future__ import annotations

from app.ai.safety import SYSTEM_GUARD

LANGUAGES = {"en": "English", "ar": "Arabic (Modern Standard Arabic, right-to-left)", "ru": "Russian", "de": "German"}

_GERMAN_WORDS = {"der", "die", "das", "und", "ist", "nicht", "mit", "für", "bei", "ein", "eine", "wie", "was", "welche", "welcher", "wird", "werden", "erste", "wahl", "sind", "oder", "zur", "zum", "des", "dem", "den"}
# distinctly German medical vocabulary: one hit is already strong evidence (these words do not occur in English text)
_GERMAN_MEDICAL = {
    "behandlung", "therapie", "leitlinie", "leitlinien", "diagnostik", "symptome", "ursachen", "erkrankung", "erkrankungen", "entzündung", "untersuchung",
    "akute", "akuten", "akuter", "chronische", "chronischen", "patienten", "krankheit", "medikamente", "nebenwirkungen", "dosierung", "wirkung",
    "blutdruck", "schmerzen", "vorbeugung", "prophylaxe", "wirkstoff", "risikofaktoren",
}


def detect_language(text: str) -> str | None:
    """Detect the language of a user message when it is clearly Arabic, Russian or German; otherwise None."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 3:
        return None
    n = len(letters)
    if sum("؀" <= c <= "ۿ" for c in letters) / n > 0.4:
        return "ar"
    if sum("Ѐ" <= c <= "ӿ" for c in letters) / n > 0.4:
        return "ru"
    words = [w.lower().strip(".:;!()") for w in text.replace("?", " ").replace(",", " ").split()]
    score = sum(w in _GERMAN_WORDS for w in words) + 2 * sum(w in _GERMAN_MEDICAL for w in words)
    if any(c in text for c in "äöüß") and score >= 1 or score >= 3:
        return "de"
    return None


LEVEL_GUIDANCE = {
    "premed": "The learner is pre-medical: use plain language, define every medical term, use analogies, avoid unexplained jargon.",
    "student": "The learner is a medical student: explain mechanisms and pathophysiology, connect basic science to clinical features, flag high-yield exam points.",
    "intern": "The learner is an intern: be practical and ward-oriented — initial assessment, first-line investigations and management, red flags, when to escalate.",
    "resident": "The learner is a resident: assume a strong foundation; go deeper into nuance, evidence quality, guideline differences and controversies.",
    "doctor": "The reader is a qualified doctor: be concise and evidence-focused, cite guideline-level detail, and state clearly where evidence is limited or conflicting.",
}

STYLE_GUIDANCE = {
    "visual": "Prefer tables, bullet lists, flow-style steps and mnemonics over long prose.",
    "concise": "Be concise: short paragraphs, essential points first.",
    "detailed": "Be thorough and explanatory, with reasoning shown step by step.",
    "clinical": "Teach through clinical reasoning: frame explanations around typical patient presentations.",
    "balanced": "Balance brevity with explanation.",
}

# Fixed sentences for the explanation preferences a learner chose in their profile (see app/services/learner_prefs.py). answer_depth is
# applied by the answer engine, not here. Nothing the user typed is ever interpolated into these.
TEACHING_GUIDANCE = {
    "tone:friendly": "Use a warm, encouraging tone.",
    "tone:professional": "Use a formal, professional tone, like a senior colleague: no small talk or praise.",
    "tone:socratic": "Teach Socratically: give a brief orientation, then guide with one to three targeted questions before the full explanation, unless the learner asks for the answer directly.",
    "analogies": "Use short, accurate analogies to make mechanisms intuitive; an analogy never replaces the precise explanation.",
    "mnemonics": "Add a well-known mnemonic or memory hook for lists and high-yield facts when an established one exists; do not invent obscure ones.",
    "clinical_examples": "Tie each concept to a brief, typical clinical scenario.",
    "check_understanding": "Finish with one or two short self-check questions; give their answers only after the learner replies.",
}

STRUCTURE_RULES = (
    "Structure the answer with Markdown headings (##) using ONLY the sections that are genuinely relevant to the question, "
    "chosen from: Definition, Mechanism, Pathophysiology, Clinical features, Diagnosis, Differential diagnosis, Investigations, "
    "Treatment, Complications, Prognosis, Clinical pearls, Exam points (write the headings in the answer language). Do not force irrelevant sections; a simple question "
    "deserves a short direct answer. Do not add a References section yourself — sources are attached by the system."
)

CITATION_RULES = (
    "CITATIONS: End EVERY sentence that states a medical fact drawn from the sources with the supporting marker(s), written exactly "
    "as [S1], [S2] in ASCII square brackets (e.g. 'First-line therapy is X [S2].'). Use only markers that exist in the provided sources. If sources disagree, say so explicitly and "
    "attribute each position to its source and date. The sources are retrieved automatically and may be unrelated to the question. Use a source only where it genuinely supports a statement. "
    "If the sources do not address the question, or only part of it, do NOT refuse and do NOT summarise unrelated sources: answer the question fully from general medical education knowledge, "
    "say once, in one short sentence, that this part is not covered by the retrieved sources (so it is not source-verified), and cite only what the sources actually support. "
    "Never invent references, URLs, DOIs, PMIDs, guideline names, trial names, statistics or drug doses. Never invent conditions, thresholds or rules "
    "(\"only if the glucose is below...\", \"give a bolus when...\") that the sources or established guidelines do not state: if you are not sure of a rule, leave it out. "
    "Finish every list or table you start; if the answer would be too long, shorten each part rather than stopping in the middle. Do not use HTML tags such as <br>; use plain Markdown."
)

NO_SOURCES_RULES = (
    "No reference sources were retrieved for this question. Answer from general medical education knowledge only, be explicit about "
    "uncertainty, do not fabricate citations, references, guideline names or drug doses, and state that the answer is not source-verified."
)

SAFETY_RULES = (
    "SAFETY: ANATOVA is an educational platform. Distinguish educational explanation from individual medical advice; never diagnose or "
    "prescribe for a specific real person. For possible emergencies advise contacting emergency services. Never present uncertain "
    "information as certain. Give drug doses only if they appear in the provided sources; otherwise say to consult an authoritative "
    "formulary (e.g. national formulary or the product label)."
)


def learner_block(ctx: dict) -> str:
    lines = [LEVEL_GUIDANCE.get(ctx.get("level", "student"), LEVEL_GUIDANCE["student"])]
    lines.append(STYLE_GUIDANCE.get(ctx.get("learning_style", "balanced"), STYLE_GUIDANCE["balanced"]))
    if ctx.get("specialty"):
        lines.append(f"The learner's specialty interest is {ctx['specialty']}; use specialty-relevant examples where natural.")
    if ctx.get("target_exam"):
        lines.append(f"They are preparing for {ctx['target_exam']}; highlight exam-relevant points when useful.")
    teaching = ctx.get("teaching") or {}
    keys = ([f"tone:{teaching['tone']}"] if teaching.get("tone") else []) + [k for k in ("analogies", "mnemonics", "clinical_examples", "check_understanding") if teaching.get(k)]
    chosen = [TEACHING_GUIDANCE[k] for k in keys if k in TEACHING_GUIDANCE]
    if chosen:
        lines.append("Explanation preferences the learner chose (follow them unless the requested answer mode says otherwise): " + " ".join(chosen))
    weak = ctx.get("weak_subjects") or []
    if weak:
        lines.append(f"Their weaker areas (from practice performance) are: {', '.join(weak[:4])}. Reinforce fundamentals when the topic overlaps.")
    acc = ctx.get("accuracy")
    if acc is not None and ctx.get("attempts", 0) >= 20:
        lines.append(f"Recent question accuracy is {round(acc * 100)}%; {'increase depth and difficulty' if acc > 0.8 else 'reinforce basics before advanced detail' if acc < 0.55 else 'keep depth moderate'}.")
    return "\n".join(f"- {l}" for l in lines)


def language_block(language: str) -> str:
    name = LANGUAGES.get(language, "English")
    extra = ""
    if language != "en":
        extra = " Keep standard medical terminology accurate: give the established local term and, on first use, the international (Latin/English) term in parentheses. Drug names stay in their international nonproprietary form."
    return f"Respond in {name}.{extra} Source markers like [S1] must stay in Latin characters."


def language_final(language: str) -> str:
    """The closing, non-negotiable language rule. English instructions and English sources must never pull a Russian/Arabic/German answer into English."""
    if language == "en":
        return ""
    name = LANGUAGES.get(language, "English")
    return (
        f"FINAL LANGUAGE RULE (mandatory): write the ENTIRE answer in {name}, including every heading, table header and list label (translate section names such as Definition or Mechanism). "
        "The question may be very short, and the sources and these instructions are in English: that is never a reason to answer in English or in any other language. "
        "Keep only drug names, units, scales and standard abbreviations in their international form."
    )


def build_system_prompt(ctx: dict, *, language: str, has_sources: bool, mode: str = "chat", extra: str = "", generic_structure: bool = True) -> str:
    role = {
        "chat": "You are ANATOVA, an expert medical tutor for medical students, interns, residents and doctors.",
        "research": "You are ANATOVA's medical research synthesizer. You produce evidence-grounded answers strictly from retrieved sources.",
        "case": "You are ANATOVA's clinical-case tutor. You guide reasoning with Socratic questions and hints; you never reveal hidden case answers before the learner commits to them.",
        "search": "You are ANATOVA's medical search summarizer. Summarize only what the retrieved sources say.",
    }.get(mode, "You are ANATOVA, an expert medical tutor.")
    parts = [role, SYSTEM_GUARD, SAFETY_RULES, "Learner profile:\n" + learner_block(ctx), language_block(language)]
    parts.append(CITATION_RULES if has_sources else NO_SOURCES_RULES)
    if mode in ("chat", "research") and generic_structure:  # an answer-engine template brings its own structure
        parts.append(STRUCTURE_RULES)
    if extra:
        parts.append(extra)
    parts.append(language_final(language))  # last, so it is the instruction the model weighs most
    return "\n\n".join(parts)


RESEARCH_FORMAT = (
    "Write a research-style answer in Markdown with these sections (omit a section only if empty):\n"
    "## Summary — 2-4 sentences answering the question directly.\n"
    "## Key evidence — bullet points, each citing sources with [S#] and naming the evidence type and year when known.\n"
    "## Guideline recommendations — what guidelines/consensus bodies recommend, with source and date.\n"
    "## Disagreements & uncertainty — conflicts between sources (who says what, when) and gaps in evidence.\n"
    "## Practical / exam points — brief, only if useful.\n"
    "Lead with the strongest evidence (guidelines, systematic reviews, RCTs) and be explicit when only weaker evidence is available."
)
