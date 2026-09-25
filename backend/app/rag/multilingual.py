"""Language-aware normalisation and light stemming for lexical (BM25) retrieval in English, German, Russian and Arabic.

These are deliberately light, deterministic stemmers (no external models): the same pipeline runs at index time and at query
time, so recall improves without introducing a dependency. Cross-language matching is the job of the multilingual
embedding model and of query expansion, not of this module.
"""

from __future__ import annotations

import re
import unicodedata

# ------------------------------------------------------------------ Arabic

_AR_DIACRITICS = re.compile("[ً-ٰٟۖ-ۭ]")
_AR_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال")
_AR_SUFFIXES = ("هما", "ات", "ان", "ون", "ين", "ها", "هم", "ه", "ي")


def normalize_arabic(word: str) -> str:
    w = _AR_DIACRITICS.sub("", word).replace("ـ", "")  # tashkeel and tatweel
    for a in "أإآٱ":
        w = w.replace(a, "ا")
    return w.replace("ى", "ي").replace("ة", "ه")


def stem_arabic(word: str) -> str:
    w = normalize_arabic(word)
    for p in _AR_PREFIXES:
        if w.startswith(p) and len(w) - len(p) >= 3:
            w = w[len(p):]
            break
    for s in _AR_SUFFIXES:
        if w.endswith(s) and len(w) - len(s) >= 3:
            w = w[: -len(s)]
            break
    return w


# ------------------------------------------------------------------ Russian

_RU_ENDINGS = sorted(
    [
        "ами", "ями", "ого", "его", "ому", "ему", "ыми", "ими", "иях", "ях", "ах", "ов", "ев", "ей", "ий", "ый", "ой", "ая", "яя", "ое", "ее", "ые", "ие",
        "ую", "юю", "ам", "ям", "ом", "ем", "ою", "ею", "ия", "ья", "ии", "ией", "ию", "иям", "иями", "ть", "ется", "ются", "ение", "ения",  # verb endings such as -ит/-ет are omitted on purpose: they would corrupt nouns (аппендицит)
        "а", "я", "у", "ю", "ы", "и", "е", "о", "ь", "й",
    ],
    key=len,
    reverse=True,
)


def stem_russian(word: str) -> str:
    w = word.replace("ё", "е")
    if len(w) < 4:
        return w
    for e in _RU_ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 3:
            return w[: -len(e)]
    return w


# ------------------------------------------------------------------ German

_DE_FOLD = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})
_DE_ENDINGS = ("ungen", "ung", "heit", "keit", "lich", "ern", "em", "er", "en", "es", "e", "s", "n")
# common medical morphemes (already folded) used to split compounds such as "Blinddarmentzuendung" -> blinddarm + entzundung
_DE_HEADS = (
    "entzundung", "erkrankung", "therapie", "behandlung", "diagnostik", "syndrom", "insuffizienz", "storung", "infektion", "karzinom", "schmerzen",
    "operation", "untersuchung", "prophylaxe", "impfung", "vergiftung", "blutung", "embolie", "thrombose", "tumor", "krankheit", "beschwerden",
)
_DE_MODIFIERS = (
    "blinddarm", "herz", "lungen", "nieren", "leber", "magen", "darm", "gehirn", "hirn", "knochen", "gelenk", "haut", "augen", "ohren", "schilddrusen",
    "bauchspeicheldrusen", "zucker", "blut", "brust", "prostata", "gebarmutter", "harnwegs", "atemwegs",
)


def fold_german(word: str) -> str:
    return word.translate(_DE_FOLD)  # transliterations (ae/oe/ue) are left alone: folding them would corrupt English words


def stem_german(word: str) -> str:
    w = fold_german(word)
    if len(w) < 5:
        return w
    for e in _DE_ENDINGS:
        if w.endswith(e) and len(w) - len(e) >= 4:
            return w[: -len(e)]
    return w


def split_german_compound(word: str) -> list[str]:
    """Split a compound on known medical heads/modifiers ('blinddarmentzundung' -> ['blinddarm', 'entzundung']); [] if none found."""
    w = fold_german(word)
    if len(w) < 10:
        return []
    parts: list[str] = []
    for h in _DE_HEADS:
        if w.endswith(h) and len(w) > len(h) + 2:
            rest = w[: -len(h)].rstrip("s")
            parts = [rest, h]
            break
    if not parts:
        for m in _DE_MODIFIERS:
            if w.startswith(m) and len(w) > len(m) + 3:
                parts = [m, w[len(m):].lstrip("s")]
                break
    return [stem_german(p) for p in parts if len(p) >= 4]


# ------------------------------------------------------------------ English (kept identical to the original lexical stemmer)


def stem_english(w: str) -> str:
    if not w.isascii() or len(w) < 5:
        return w
    for suf in ("ations", "ation", "ities", "ity", "ings", "ing", "ies", "ied", "es", "ed", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)] + ("y" if suf in ("ies", "ied") else "")
    return w


# ------------------------------------------------------------------ stop words

_STOP_BASE = """a an the and or of to in on for with without by from as at is are was were be been being it its this that these those
which who whom what when where why how do does did done not no nor but if then than so such can could may might must shall
should will would into over under between about after before during also very more most other some any each per via vs
der die das und oder von zu mit ohne für auf ist sind war waren nicht ein eine einer eines dem den des im am bei bei zur zum wie wird werden
kann können bei nach als auch nur noch sich
и в во не что он на я с со как а то все она так его но да ты к у же вы за бы по только ее мне было вот от меня это при для или также
если чем быть был была были может можно
في من على إلى عن مع هذا هذه ذلك التي الذي هو هي أن إن كان كانت يكون تكون او أو ثم قد لا ما كل بعد قبل بين حتى عند""".split()

STOPWORDS: frozenset[str] = frozenset(_STOP_BASE) | frozenset(normalize_arabic(w) for w in _STOP_BASE) | frozenset(fold_german(w) for w in _STOP_BASE)

_ARABIC = re.compile("[؀-ۿ]")
_CYRILLIC = re.compile("[Ѐ-ӿ]")
_GERMAN_CHARS = re.compile("[äöüß]")
_WORD = re.compile(r"[\w]+", re.UNICODE)


def normalize_token(word: str, lang: str | None = None) -> list[str]:
    """Return the index/query terms for one lower-cased word (usually one; German compounds add their parts)."""
    if _ARABIC.search(word):
        w = stem_arabic(word)
        return [] if w in STOPWORDS or len(w) < 2 else [w]
    if _CYRILLIC.search(word):
        w = stem_russian(word)
        return [] if w in STOPWORDS or len(w) < 2 else [w]
    if lang == "de" or (lang is None and _GERMAN_CHARS.search(word)):
        if fold_german(word) in STOPWORDS:
            return []
        stem = stem_german(word)
        return [stem, *[p for p in split_german_compound(word) if p != stem]]
    return [stem_english(word)]


def tokenize(text: str, lang: str | None = None) -> list[str]:
    text = _AR_DIACRITICS.sub("", unicodedata.normalize("NFKC", text.lower())).replace("ـ", "")  # combining marks are not \w: strip before splitting
    out: list[str] = []
    for w in _WORD.findall(text):
        if w in STOPWORDS or len(w) <= 1:
            continue
        out.extend(normalize_token(w, lang))
    return out
