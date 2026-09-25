"""Authority tiers for domains, evidence-type classification and recency weighting."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

from app.research.source_registry import TIER_SCORE as _TIER_SCORE
from app.research.source_registry import classify_source, host_of


def domain_of(url: str) -> str:
    return host_of(url)


def classify_domain(url: str) -> tuple[int, float, str]:
    """Return (tier 1..5, authority score, publisher label). Data lives in `source_registry`."""
    c = classify_source(url)
    return c.tier, c.score, c.publisher


def tier_score(tier: int) -> float:
    return _TIER_SCORE.get(tier, 0.15)


def is_authoritative(url: str, max_tier: int = 3) -> bool:
    return classify_domain(url)[0] <= max_tier


# ------------------------------------------------------------------ evidence classification

EVIDENCE_RANK = {
    "guideline": 7,
    "systematic_review": 6,
    "meta_analysis": 6,
    "rct": 5,
    "clinical_trial": 4,
    "drug_label": 4,
    "observational": 3,
    "review": 2,
    "textbook": 2,
    "educational": 1,
    "case_report": 1,
    "opinion": 1,
    "other": 0,
}

EVIDENCE_LABELS = {
    "guideline": "Guideline / consensus",
    "systematic_review": "Systematic review",
    "meta_analysis": "Meta-analysis",
    "rct": "Randomized controlled trial",
    "clinical_trial": "Clinical trial",
    "drug_label": "Drug label / regulatory",
    "observational": "Observational study",
    "review": "Narrative review",
    "textbook": "Textbook / reference",
    "educational": "Educational resource",
    "case_report": "Case report / series",
    "opinion": "Editorial / opinion",
    "other": "Unclassified",
}

_PUBTYPE_MAP = [
    (("practice guideline", "guideline", "consensus development conference", "consensus statement"), "guideline"),
    (("meta-analysis",), "meta_analysis"),
    (("systematic review",), "systematic_review"),
    (("randomized controlled trial", "pragmatic clinical trial"), "rct"),
    (("clinical trial", "controlled clinical trial", "equivalence trial"), "clinical_trial"),
    (("observational study", "cohort studies", "case-control studies", "cross-sectional studies", "comparative study", "multicenter study"), "observational"),
    (("review",), "review"),
    (("case reports",), "case_report"),
    (("editorial", "comment", "letter", "news", "opinion"), "opinion"),
]


def classify_evidence(pub_types: list[str] | None = None, title: str = "", abstract: str = "", url: str = "") -> str:
    """Best-effort evidence type from database metadata first, then title/abstract cues."""
    types = [t.lower() for t in (pub_types or [])]
    for keys, label in _PUBTYPE_MAP:
        if any(any(k == t or (k in t and k != "review") for k in keys) for t in types):
            return label
    if any(t.endswith("review") for t in types) and "systematic" not in " ".join(types):
        text = f"{title} {abstract[:400]}".lower()
        if "systematic review" in text:
            return "systematic_review"
        if "meta-analysis" in text or "meta analysis" in text:
            return "meta_analysis"
        return "review"
    text = f"{title} {abstract[:600]}".lower()
    if re.search(r"\bmeta-?analysis\b", text):
        return "meta_analysis"
    if "systematic review" in text:
        return "systematic_review"
    if re.search(r"\b(guideline|recommendations? (of|from)|consensus statement|position statement)\b", text):
        return "guideline"
    if re.search(r"randomi[sz]ed", text) and re.search(r"trial|controlled", text):
        return "rct"
    if re.search(r"\b(cohort|case-control|cross-sectional|retrospective|prospective)\b", text):
        return "observational"
    if re.search(r"\bcase report\b", text):
        return "case_report"
    ml = _multilingual_evidence(text)
    if ml:
        return ml
    host = domain_of(url)
    if "ncbi.nlm.nih.gov" in host and "/books/" in url:
        return "textbook"
    if any(h in host for h in ("msdmanuals.com", "statpearls.com", "uptodate.com")):
        return "textbook"
    if any(h in host for h in ("who.int", "cdc.gov", "nice.org.uk", "cochrane")):
        return "guideline" if re.search(r"guideline|recommend", text + url.lower()) else "educational"
    if any(h in host for h in ("fda.gov", "ema.europa.eu")):
        return "drug_label"
    if "review" in text or re.search(r"übersichtsarbeit|обзор|مراجعة", text):
        return "review"
    return "other"


_ML_CUES: list[tuple[str, re.Pattern[str]]] = [
    ("meta_analysis", re.compile(r"meta-?analyse|метаанализ|мета-анализ|تحليل تلوي|تحليل ميتا")),
    ("systematic_review", re.compile(r"systematische[rn]? (übersicht|uebersicht|review)|систематическ\w+ обзор|مراجعة منهجية")),
    ("guideline", re.compile(r"leitlinie|handlungsempfehlung|versorgungsleitlinie|клиническ\w+ рекомендаци|إرشادات|دليل إرشادي|توصيات (سريرية|طبية)")),
    ("rct", re.compile(r"randomisiert\w* kontrollierte|randomisiert\w* (studie|doppelblind)|рандомизированн\w+|تجربة عشوائية|تجارب عشوائية|عشوائية مضبوطة")),
    ("observational", re.compile(r"kohortenstudie|fall-kontroll|когортн\w+|случай-контроль|دراسة الأتراب|دراسة أترابية|الحالات والشواهد")),
    ("case_report", re.compile(r"fallbericht|клинический случай|описание случая|تقرير حالة")),
]


def _multilingual_evidence(text: str) -> str | None:
    """Evidence cues in German, Russian and Arabic titles/abstracts (PubMed publication types are always English)."""
    for label, rx in _ML_CUES:
        if rx.search(text):
            return label
    return None


def parse_year(published: str) -> int | None:
    m = re.match(r"(\d{4})", published or "")
    return int(m.group(1)) if m else None


def recency_score(published: str, evidence_type: str = "other", today: date | None = None) -> float:
    """1.0 for very recent; decays with a half-life that depends on how quickly the evidence type dates."""
    year = parse_year(published)
    if year is None:
        return 0.35
    age = max(0.0, (today or date.today()).year - year)
    half_life = {"guideline": 6.0, "drug_label": 5.0, "systematic_review": 8.0, "meta_analysis": 8.0, "textbook": 12.0}.get(evidence_type, 9.0)
    return float(0.5 ** (age / half_life))


def source_weight(authority: float, evidence_type: str, published: str) -> float:
    """Combined prior used in reranking: authority, evidence strength and recency."""
    return 0.45 * authority + 0.35 * (EVIDENCE_RANK.get(evidence_type, 0) / 7.0) + 0.20 * recency_score(published, evidence_type)


# ------------------------------------------------------------------ multi-factor ranking

# Explicit, testable weights (sum to 1). Authority alone never decides the order: a tier-1 source that barely matches the
# query loses to a well-matching tier-2 source, while low-authority sources are capped so they cannot outrank guidelines.
RANK_WEIGHTS = {"authority": 0.22, "evidence": 0.20, "recency": 0.12, "relevance": 0.24, "language": 0.06, "kind": 0.06, "quality": 0.10}
KIND_PRIOR = {"regulator": 1.0, "guideline_body": 0.95, "government": 0.9, "society": 0.85, "journal": 0.8, "database": 0.75, "university": 0.7, "reference": 0.6, "aggregator": 0.5, "consumer": 0.25, "other": 0.3}
TIER_CAP = {4: 0.55, 5: 0.40}  # ceiling on the final score of consumer / unverified sources

_HIGH_QUALITY_JOURNALS = (
    "new england journal of medicine", "the lancet", "lancet ", "jama", "bmj", "nature medicine", "annals of internal medicine", "cochrane database",
    "circulation", "european heart journal", "journal of the american college of cardiology", "diabetes care", "gastroenterology",
    "deutsches ärzteblatt", "deutsches arzteblatt", "russian cardiology journal", "российский кардиологический журнал", "eastern mediterranean health journal",
)
_PREPRINT = re.compile(r"preprint|medrxiv|biorxiv|ssrn|researchsquare|research square|arxiv", re.I)


def language_relevance(doc_lang: str, user_lang: str, expansion_langs: tuple[str, ...] | list[str] = ()) -> float:
    """1.0 same language as the user; English keeps a high value because most medical evidence is published in English."""
    d, u = (doc_lang or "en")[:2].lower(), (user_lang or "en")[:2].lower()
    if d == u:
        return 1.0
    if d in expansion_langs:
        return 0.8
    return 0.75 if d == "en" else 0.45


def publication_quality(*, journal: str = "", publisher: str = "", origin: str = "", evidence_type: str = "other", retracted: bool = False) -> float:
    """0..1 indicator of editorial quality control (indexing, peer review, retraction status, preprint status)."""
    if retracted:
        return 0.0
    label = f"{journal} {publisher}".lower()
    if _PREPRINT.search(label) or evidence_type == "preprint":
        return 0.25
    if any(re.search(rf"(?<!\w){re.escape(j.strip())}(?!\w)", label) for j in _HIGH_QUALITY_JOURNALS):
        return 1.0
    if origin in ("pubmed", "europepmc"):
        return 0.75  # MEDLINE / PMC indexed, peer reviewed
    if origin == "openalex":
        return 0.6  # scholarly index, not necessarily MEDLINE
    if origin in ("seed", "upload", "admin"):
        return 0.6
    return 0.5


@dataclass
class RankBreakdown:
    total: float
    components: dict[str, float] = field(default_factory=dict)
    capped: bool = False

    def as_dict(self) -> dict:
        return {"total": round(self.total, 4), "capped": self.capped, **{k: round(v, 3) for k, v in self.components.items()}}


def _components(*, authority: float, evidence_type: str, published: str, kind: str, doc_lang: str, user_lang: str, expansion_langs, quality: float) -> dict[str, float]:
    return {
        "authority": authority,
        "evidence": EVIDENCE_RANK.get(evidence_type, 0) / 7.0,
        "recency": recency_score(published, evidence_type),
        "language": language_relevance(doc_lang, user_lang, tuple(expansion_langs or ())),
        "kind": KIND_PRIOR.get(kind, 0.3),
        "quality": quality,
    }


def rank_source(
    *, authority: float, tier: int, evidence_type: str, published: str = "", relevance: float, kind: str = "other", doc_lang: str = "en",
    user_lang: str = "en", expansion_langs=(), quality: float = 0.5, weights: dict[str, float] | None = None,
) -> RankBreakdown:
    """Full ranking score in 0..1 combining authority, evidence strength, recency, query relevance, language, source kind and quality."""
    w = weights or RANK_WEIGHTS
    comp = _components(authority=authority, evidence_type=evidence_type, published=published, kind=kind, doc_lang=doc_lang, user_lang=user_lang, expansion_langs=expansion_langs, quality=quality)
    comp["relevance"] = max(0.0, min(1.0, relevance))
    total = sum(w[k] * comp[k] for k in w)
    cap = TIER_CAP.get(tier)
    capped = cap is not None and total > cap
    return RankBreakdown(min(total, cap) if cap is not None else total, comp, capped)


def source_prior(
    *, authority: float, tier: int, evidence_type: str, published: str = "", kind: str = "other", doc_lang: str = "en", user_lang: str = "en",
    expansion_langs=(), quality: float = 0.5,
) -> float:
    """Query-independent part of the ranking (everything except relevance), rescaled to 0..1 for use inside passage scoring."""
    comp = _components(authority=authority, evidence_type=evidence_type, published=published, kind=kind, doc_lang=doc_lang, user_lang=user_lang, expansion_langs=expansion_langs, quality=quality)
    weights = {k: v for k, v in RANK_WEIGHTS.items() if k != "relevance"}
    prior = sum(weights[k] * comp[k] for k in weights) / sum(weights.values())
    cap = TIER_CAP.get(tier)
    return min(prior, cap) if cap is not None else prior
