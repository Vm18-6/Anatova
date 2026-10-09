"""Deterministic free-text matching used for grading diagnoses, differentials, management and checklists."""

from __future__ import annotations

import re
import unicodedata

_ABBREV = {
    "mi": "myocardial infarction", "stemi": "st elevation myocardial infarction", "nstemi": "non st elevation myocardial infarction",
    "pe": "pulmonary embolism", "dvt": "deep vein thrombosis", "cap": "community acquired pneumonia", "uti": "urinary tract infection",
    "dka": "diabetic ketoacidosis", "copd": "chronic obstructive pulmonary disease", "gerd": "gastroesophageal reflux disease",
    "ecg": "electrocardiogram", "ekg": "electrocardiogram", "cxr": "chest x ray", "ct": "computed tomography", "mri": "magnetic resonance imaging",
    "iv": "intravenous", "im": "intramuscular", "po": "oral", "bp": "blood pressure", "hr": "heart rate", "rr": "respiratory rate",
    "abg": "arterial blood gas", "fbc": "full blood count", "cbc": "full blood count", "u&e": "urea and electrolytes", "lfts": "liver function tests",
    "tsh": "thyroid stimulating hormone", "hf": "heart failure", "af": "atrial fibrillation", "afib": "atrial fibrillation",
    "tia": "transient ischaemic attack", "cva": "stroke", "sah": "subarachnoid haemorrhage", "ards": "acute respiratory distress syndrome",
    "hiv": "human immunodeficiency virus", "ibd": "inflammatory bowel disease", "sle": "systemic lupus erythematosus",
}
_SPELL = [("haem", "hem"), ("oedema", "edema"), ("ischaem", "ischem"), ("oesoph", "esoph"), ("paed", "ped"), ("anaem", "anem"), ("diarrhoea", "diarrhea"), ("foetal", "fetal"), ("leukaem", "leukem"), ("aetiolog", "etiolog"), ("oestr", "estr"), ("gynaec", "gynec")]


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    t = t.replace("&", " and ").replace("-", " ").replace("/", " ")
    t = re.sub(r"[^\w\s+]", " ", t)
    for uk, us in _SPELL:
        t = t.replace(uk, us)
    words = [_ABBREV.get(w, w) for w in t.split()]
    t = " ".join(words)
    t = re.sub(r"\b(the|a|an|of|with|and|to|for|in|on|is|are)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def _stem(w: str) -> str:
    return re.sub(r"(ies|es|s|ing|ed)$", "", w) if len(w) > 4 else w


def contains_term(text: str, term: str) -> bool:
    """True if every word of `term` appears (stem-insensitively) in `text`, order-independent for short terms."""
    nt, nterm = normalize(text), normalize(term)
    if not nterm:
        return False
    if nterm in nt:
        return True
    tw = {_stem(w) for w in nt.split()}
    need = [_stem(w) for w in nterm.split()]
    return all(w in tw for w in need)


def match_any(text: str, terms: list[str]) -> str | None:
    for t in terms:
        if contains_term(text, t):
            return t
    return None


def match_groups(text: str, groups: list[list[str]]) -> bool:
    """`groups` is an AND of OR-lists: every group must have at least one matching alternative."""
    return all(any(contains_term(text, alt) for alt in group) for group in groups)


_COMPOUND = re.compile(r"\b(and|also|plus|as well as|then)\b|\?.*\?", re.I | re.S)


def is_compound(text: str) -> bool:
    """Does the (English) message ask more than one thing? ('When did it start and how long does it last?', 'Any fever? Any cough?')"""
    return bool(_COMPOUND.search(text or ""))


_SPLIT = re.compile(r"(?<=[?\u061f])\s+|\s+(?:and also|and|then|и|а также|و|und|sowie)\s+", re.I)


def split_parts(text: str) -> list[str]:
    """The separate questions in one message ('What is your weight? Any family history?', 'when did it start and how long does it last'). A piece
    of fewer than two words is not a question of its own and stays with its neighbour."""
    pieces = [p.strip(" ,;") for p in _SPLIT.split(text.strip()) if p and p.strip(" ,;")]
    merged: list[str] = []
    for p in pieces:
        if merged and len(p.split()) < 2:
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    return merged


def best_items(text: str, items: list[dict], fields: tuple[str, ...] = ("question", "topic", "label"), threshold: float = 0.34, limit: int = 2) -> list[dict]:
    """The closest authored item and, when the message clearly asks several things, the next closest one(s) too."""
    first = best_item(text, items, fields, threshold)
    if not first:
        return []
    out = [first]
    if limit > 1 and is_compound(text):
        rest = [i for i in items if i is not first]
        while rest and len(out) < limit:
            nxt = best_item(text, rest, fields, max(threshold, 0.45))
            if not nxt:
                break
            out.append(nxt)
            rest = [i for i in rest if i is not nxt]
    return out


def best_item(text: str, items: list[dict], fields: tuple[str, ...] = ("question", "topic", "label"), threshold: float = 0.34) -> dict | None:
    """Map a free-text learner question/order to the closest authored item by token overlap."""
    tq = {_stem(w) for w in normalize(text).split() if len(w) > 2}
    if not tq:
        return None
    best, best_score = None, 0.0
    for it in items:
        blob = " ".join(str(it.get(f, "")) for f in fields) + " " + " ".join(it.get("keywords", []))
        ti = {_stem(w) for w in normalize(blob).split() if len(w) > 2}
        if not ti:
            continue
        kw = {_stem(w) for k in it.get("keywords", []) for w in normalize(k).split()}
        overlap = len(tq & ti)
        score = overlap / max(1, min(len(tq), len(ti))) + 0.5 * (len(tq & kw) > 0)
        if score > best_score:
            best, best_score = it, score
    return best if best_score >= threshold else None
