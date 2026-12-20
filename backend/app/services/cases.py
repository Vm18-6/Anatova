"""Interactive clinical case engine. The authored case JSON holds the hidden answer key; learners only ever see revealed items."""

from __future__ import annotations

import logging
from datetime import date

from sqlalchemy.orm import Session

from app.ai import prompts
from app.ai import router as llm
from app.ai.providers import ChatMessage
from app.ai.router import AIUnavailable
from app.core.security import utcnow
from app.db.models import CaseAttempt, ClinicalCase, Conversation, Message, StudySession
from app.services import matching
from app.services import progress as prog
from app.services import translate

logger = logging.getLogger("anatova.cases")

STAGES = ["presentation", "history", "examination", "investigations", "differential", "diagnosis", "management", "followup"]
STAGE_TITLES = {
    "presentation": "Presentation", "history": "History", "examination": "Examination", "investigations": "Investigations",
    "differential": "Differential", "diagnosis": "Diagnosis", "management": "Management", "followup": "Follow-up",
}
WEIGHTS = {"history": 0.15, "examination": 0.10, "investigations": 0.15, "differential": 0.15, "diagnosis": 0.25, "management": 0.20}


def new_state() -> dict:
    return {"history": [], "examination": [], "investigations": [], "differential": None, "diagnosis": None, "management": None, "marks": {}, "hints_used": 0}


def _items(case: ClinicalCase, stage: str) -> list[dict]:
    return (case.data.get(stage) or {}).get("items", [])


def learner_view(case: ClinicalCase, att: CaseAttempt) -> dict:
    """Everything the learner is allowed to see at this point of the attempt (no answer key)."""
    d, st = case.data, att.state
    stage = STAGES[att.stage_index]
    view = {
        "attempt_id": att.id, "case_id": case.id, "title": case.title, "specialty": case.specialty, "status": att.status, "stage": stage, "stage_index": att.stage_index,
        "stages": [{"id": s, "title": STAGE_TITLES[s]} for s in STAGES], "patient": d.get("patient", {}),
        "presentation": d.get("presentation", {}), "revealed": {}, "menus": {}, "submitted": {k: st.get(k) for k in ("differential", "diagnosis", "management")},
    }
    for s in ("history", "examination", "investigations"):
        by_id = {i["id"]: i for i in _items(case, s)}
        key_field = {"history": "answer", "examination": "finding", "investigations": "result"}[s]
        label_field = {"history": "question", "examination": "label", "investigations": "label"}[s]
        view["revealed"][s] = [{"id": i, "label": by_id[i][label_field], "result": by_id[i][key_field]} for i in st[s] if i in by_id]
        view["menus"][s] = [{"id": i["id"], "label": i[label_field], "done": i["id"] in st[s]} for i in _items(case, s)] if s != "history" else []
    if att.stage_index >= STAGES.index("followup") or att.status == "completed":
        view["followup"] = d.get("followup", {})
    if att.status == "completed":
        view["final"] = att.state.get("final")
        view["presentation_note"] = att.state.get("presentation_note", "")
    return view


def _require_stage(att: CaseAttempt, stage: str) -> None:
    if att.status != "in_progress":
        raise ValueError("This attempt is finished.")
    if STAGES[att.stage_index] != stage:
        raise ValueError(f"This action belongs to the '{STAGE_TITLES[stage]}' stage; you are on '{STAGE_TITLES[STAGES[att.stage_index]]}'.")


def ask_history(case: ClinicalCase, att: CaseAttempt, item_id: str | None, text: str | None, english: str | None = None) -> dict:
    _require_stage(att, "history")
    items = _items(case, "history")
    chosen = [i for i in items if i["id"] == item_id][:1] if item_id else matching.best_items(english or text or "", items)  # a message asking two things gets both answered
    if not chosen:
        return {"matched": False, "answer": "The patient has nothing relevant to add about that (or the question was not specific enough — try rephrasing).", "id": None}
    st = dict(att.state)
    for item in chosen:
        if item["id"] not in st["history"]:
            st["history"] = [*st["history"], item["id"]]
    att.state = st
    return {"matched": True, "id": chosen[0]["id"], "ids": [i["id"] for i in chosen], "question": chosen[0]["question"], "answer": " ".join(i["answer"] for i in chosen)}


def reveal_item(case: ClinicalCase, att: CaseAttempt, stage: str, item_id: str | None, text: str | None, english: str | None = None) -> dict:
    _require_stage(att, stage)
    items = _items(case, stage)
    item = next((i for i in items if i["id"] == item_id), None) if item_id else matching.best_item(english or text or "", items, ("label",))
    if not item:
        return {"matched": False, "message": "That item is not available in this case."}
    st = dict(att.state)
    if item["id"] not in st[stage]:
        st[stage] = [*st[stage], item["id"]]
        att.state = st
    key = "finding" if stage == "examination" else "result"
    return {"matched": True, "id": item["id"], "label": item["label"], "result": item[key]}


def submit_differential(case: ClinicalCase, att: CaseAttempt, entries: list[str], english: list[str] | None = None) -> dict:
    _require_stage(att, "differential")
    spec = case.data.get("differential", {})
    expected = spec.get("expected", [])
    pairs = [(e.strip(), (english[i].strip() if english and i < len(english) else "")) for i, e in enumerate(entries) if e and e.strip()][: spec.get("max", 6)]
    entries = [e for e, _ in pairs]
    variants = [[e, en] if en and en != e else [e] for e, en in pairs]  # what they typed, and the same in English: either may match the authored English names
    found, missed = [], []
    for ex in expected:
        terms = [ex["name"], *ex.get("synonyms", [])]
        hit = any(matching.match_any(v, terms) for vs in variants for v in vs)
        (found if hit else missed).append(ex)
    required = [e for e in expected if e.get("required")]
    req_hit = sum(1 for e in required if e in found)
    coverage = len(found) / max(1, len(expected))
    score = 0.6 * (req_hit / max(1, len(required)) if required else coverage) + 0.4 * coverage
    unmatched = [e for e, vs in zip(entries, variants, strict=True) if not any(matching.match_any(v, [ex["name"], *ex.get("synonyms", [])]) for ex in expected for v in vs)]
    st = dict(att.state)
    st["differential"] = {"entries": entries, "score": round(score, 3)}
    att.state = st
    return {
        "score": round(score, 3), "matched": [e["name"] for e in found], "missed": [{"name": e["name"], "why": e.get("why", ""), "required": bool(e.get("required"))} for e in missed],
        "unrecognised": unmatched, "note": "Unrecognised entries are not necessarily wrong — they were just not on the authored list." if unmatched else "",
    }


def submit_diagnosis(case: ClinicalCase, att: CaseAttempt, text: str, english: str | None = None) -> dict:
    _require_stage(att, "diagnosis")
    spec = case.data.get("diagnosis", {})
    both = f"{text}\n{english}" if english and english != text else text  # typed text plus its English rendering
    ok = matching.match_any(both, spec.get("accepted", [])) is not None
    partial = (not ok) and matching.match_any(both, spec.get("partial", [])) is not None
    score = 1.0 if ok else 0.4 if partial else 0.0
    st = dict(att.state)
    st["diagnosis"] = {"text": text.strip()[:300], "correct": ok, "score": score}
    att.state = st
    return {"correct": ok, "partial": partial, "score": score, "diagnosis": spec.get("display", ""), "explanation": spec.get("explanation", "")}


def submit_management(case: ClinicalCase, att: CaseAttempt, text: str, english: str | None = None) -> dict:
    _require_stage(att, "management")
    spec = case.data.get("management", {})
    both = f"{text}\n{english}" if english and english != text else text
    hit, miss, pts, total = [], [], 0.0, 0.0
    for it in spec.get("checklist", []):
        w = it.get("points", 1)
        total += w
        if matching.match_groups(both, it.get("keywords", [])):
            hit.append(it["text"])
            pts += w
        else:
            miss.append({"text": it["text"], "critical": bool(it.get("critical"))})
    harmful = [a["text"] for a in spec.get("avoid", []) if matching.match_groups(both, a.get("keywords", []))]
    score = max(0.0, (pts / total if total else 0.0) - 0.15 * len(harmful))
    critical_missed = [m["text"] for m in miss if m["critical"]]
    st = dict(att.state)
    st["management"] = {"text": text.strip()[:2000], "score": round(score, 3)}
    att.state = st
    return {"score": round(score, 3), "covered": hit, "missed": miss, "harmful": harmful, "critical_missed": critical_missed, "explanation": spec.get("explanation", ""), "references": spec.get("references", [])}


def advance(case: ClinicalCase, att: CaseAttempt, note: str | None = None) -> None:
    if att.status != "in_progress":
        raise ValueError("This attempt is finished.")
    stage = STAGES[att.stage_index]
    if stage == "presentation" and note and note.strip():  # a first impression: kept to show beside the teaching points at the end, never marked
        att.state = {**att.state, "presentation_note": note.strip()[:1500]}
    if stage in ("differential", "diagnosis", "management") and not att.state.get(stage):
        raise ValueError(f"Submit your {stage} before moving on.")
    if att.stage_index < len(STAGES) - 1:
        att.stage_index += 1


def _coverage_score(case: ClinicalCase, att: CaseAttempt, stage: str) -> float:
    items = _items(case, stage)
    key = [i for i in items if i.get("key")]
    if not key:
        return 1.0 if att.state[stage] else 0.0
    got = sum(1 for i in key if i["id"] in att.state[stage])
    return got / len(key)


def _investigation_score(case: ClinicalCase, att: CaseAttempt) -> float:
    items = _items(case, "investigations")
    needed = [i for i in items if i.get("appropriate")]
    unneeded = [i for i in items if not i.get("appropriate")]
    ordered = set(att.state["investigations"])
    rec = sum(1 for i in needed if i["id"] in ordered) / max(1, len(needed))
    waste = sum(1 for i in unneeded if i["id"] in ordered) / max(1, len(unneeded)) if unneeded else 0.0
    return max(0.0, rec - 0.5 * waste)


def finish(db: Session, case: ClinicalCase, att: CaseAttempt) -> dict:
    if att.status == "completed":
        return att.state.get("final", {})
    st = att.state
    parts = {
        "history": _coverage_score(case, att, "history"),
        "examination": _coverage_score(case, att, "examination"),
        "investigations": _investigation_score(case, att),
        "differential": (st.get("differential") or {}).get("score", 0.0),
        "diagnosis": (st.get("diagnosis") or {}).get("score", 0.0),
        "management": (st.get("management") or {}).get("score", 0.0),
    }
    total = sum(parts[k] * WEIGHTS[k] for k in WEIGHTS)
    missed_hist = [i["question"] for i in _items(case, "history") if i.get("key") and i["id"] not in st["history"]]
    missed_exam = [i["label"] for i in _items(case, "examination") if i.get("key") and i["id"] not in st["examination"]]
    unnecessary = [i["label"] for i in _items(case, "investigations") if not i.get("appropriate") and i["id"] in st["investigations"]]
    final = {
        "score": round(total, 3), "components": {k: round(v, 3) for k, v in parts.items()}, "weights": WEIGHTS, "missed_key_history": missed_hist,
        "missed_key_examination": missed_exam, "unnecessary_investigations": unnecessary, "teaching_points": case.data.get("teaching_points", []),
        "followup": case.data.get("followup", {}),
    }
    st = dict(st)
    st["final"] = final
    att.state, att.status, att.score, att.finished_at = st, "completed", total, utcnow()
    db.add(StudySession(user_id=att.user_id, activity="case", subject_id=case.subject_id, started_at=att.created_at, duration_s=min(int((att.finished_at - att.created_at).total_seconds()), 3 * 3600), note=case.title[:150]))
    prog.record(db, att.user_id, case.subject_id, None, cases_completed=1, minutes=min(int((att.finished_at - att.created_at).total_seconds()) // 60, 180))
    return final


# ------------------------------------------------------------------------------------- AI tutor


def _visible_facts(case: ClinicalCase, att: CaseAttempt) -> str:
    d = case.data
    lines = [f"Patient: {d.get('patient', {})}", f"Presentation: {d.get('presentation', {}).get('text', '')}"]
    for s, kf in (("history", "answer"), ("examination", "finding"), ("investigations", "result")):
        by_id = {i["id"]: i for i in _items(case, s)}
        for iid in att.state[s]:
            it = by_id.get(iid)
            if it:
                lines.append(f"[{s}] {it.get('question') or it.get('label')}: {it[kf]}")
    if att.state.get("differential"):
        lines.append(f"Learner differential: {att.state['differential']['entries']}")
    if att.state.get("diagnosis"):
        lines.append(f"Learner diagnosis: {att.state['diagnosis']['text']}")
    return "\n".join(lines)


NL = chr(10)


def diagnosis_terms(case: ClinicalCase) -> list[str]:
    """Every way the authored case names its diagnosis (accepted, partly accepted, display name): none may appear in a hint before the diagnosis stage."""
    spec = case.data.get("diagnosis", {})
    terms = [*spec.get("accepted", []), *spec.get("partial", []), spec.get("display", "")]
    return [t for t in dict.fromkeys(str(x).strip() for x in terms) if len(t) >= 3]


def names_the_diagnosis(reply: str, terms: list[str], language: str = "en") -> bool:
    """Does the reply say what the case's diagnosis is? A phrase must appear whole; a short abbreviation only as a word of its own."""
    texts = [reply] if language == "en" else [reply, translate.to_english([reply], language)[0]]  # a reply in Arabic or Russian is checked in English too
    for text in texts:
        nt = f" {matching.normalize(text)} "
        for term in terms:
            nterm = matching.normalize(term)
            if nterm and f" {nterm} " in nt:
                return True
    return False


def tutor_reply(db: Session, case: ClinicalCase, att: CaseAttempt, message: str, language: str, learner: dict) -> dict:
    """Socratic tutor that only knows what the learner has legitimately uncovered so far."""
    conv = db.get(Conversation, att.conversation_id) if att.conversation_id else None
    if not conv:
        conv = Conversation(user_id=att.user_id, title=f"Case: {case.title}"[:200], mode="case", language=language, meta={"case_attempt_id": att.id})
        db.add(conv)
        db.flush()
        att.conversation_id = conv.id
    db.add(Message(conversation_id=conv.id, role="user", content=message))
    db.flush()
    stage = STAGES[att.stage_index]
    history = [ChatMessage(m.role, m.content) for m in conv.messages if m.role in ("user", "assistant")][-8:]
    revealed_answers = att.status == "completed" or stage == "followup"
    extra = (
        f"CASE TUTORING. Current stage: {STAGE_TITLES[stage]}. You may ONLY use the facts listed under 'Case facts revealed so far'. "
        + ("The case is finished, so you may discuss the full reasoning and teaching points." if revealed_answers else
           "Do NOT state or hint at the final diagnosis or the management answer key. Ask guiding questions, point out reasoning gaps, and suggest what to look for next.")
    )
    system = prompts.build_system_prompt(learner, language=language, has_sources=False, mode="case", extra=extra)
    if revealed_answers:
        extra_facts = f"\nTeaching points: {case.data.get('teaching_points', [])}\nDiagnosis: {case.data.get('diagnosis', {}).get('display', '')}"
    else:
        extra_facts = ""
    user_msg = f"Case facts revealed so far:\n{_visible_facts(case, att)}{extra_facts}\n\nLearner message: {message}"
    reply, provider, model = "", "", ""
    try:
        res = llm.complete("research", [*history[:-1], ChatMessage("user", user_msg)], system=system, temperature=0.4)
        reply, provider, model = res.text, res.provider, res.model
        terms = [] if revealed_answers else diagnosis_terms(case)
        if terms and names_the_diagnosis(reply, terms, language):  # the model knows medicine and said it: ask once more, then fall back to the authored hint
            again = llm.complete("research", [*history[:-1], ChatMessage("user", user_msg + NL + NL + "Your previous reply named the diagnosis. Rewrite it without naming any diagnosis or disease: ask a guiding question about what the findings so far could point to.")], system=system, temperature=0.4)
            reply, provider, model = again.text, again.provider, again.model
            if names_the_diagnosis(reply, terms, language):
                raise AIUnavailable("the tutor kept naming the diagnosis")
    except AIUnavailable:
        hints = (case.data.get("hints") or {}).get(stage, [])
        n = att.state.get("hints_used", 0)
        reply = ("(authored hint) " + hints[n % len(hints)]) if hints else "The AI tutor is unavailable right now. Review the findings you have collected and think about which condition explains all of them."
        st = dict(att.state)
        st["hints_used"] = n + 1
        att.state = st
        provider, model = "authored", "hints"
    db.add(Message(conversation_id=conv.id, role="assistant", content=reply, provider=provider, model=model))
    db.commit()
    return {"reply": reply, "provider": provider, "model": model, "conversation_id": conv.id}


# ------------------------------------------------------------------------------------- schema validation for authored/generated cases


def validate_case_schema(data: dict) -> list[str]:
    issues: list[str] = []
    for key in ("patient", "presentation", "history", "examination", "investigations", "differential", "diagnosis", "management"):
        if key not in data:
            issues.append(f"missing '{key}'")
    if issues:
        return issues
    if not data["presentation"].get("text"):
        issues.append("presentation.text is empty")
    for s, need in (("history", ("id", "question", "answer")), ("examination", ("id", "label", "finding")), ("investigations", ("id", "label", "result"))):
        its = data[s].get("items", [])
        if len(its) < 3:
            issues.append(f"{s} needs at least 3 items")
        ids = [i.get("id") for i in its]
        if len(set(ids)) != len(ids):
            issues.append(f"{s} has duplicate ids")
        for i in its:
            if any(not i.get(k) for k in need):
                issues.append(f"{s} item {i.get('id')} is incomplete")
    if not data["diagnosis"].get("accepted"):
        issues.append("diagnosis.accepted is empty")
    if not data["differential"].get("expected"):
        issues.append("differential.expected is empty")
    if not data["management"].get("checklist"):
        issues.append("management.checklist is empty")
    return issues


__all__ = ["date"]
