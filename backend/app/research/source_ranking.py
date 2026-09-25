"""Authority tiers for domains, evidence-type classification and recency weighting."""

from __future__ import annotations

import re
from datetime import date
from urllib.parse import urlparse

# (tier, authority score, publisher label)
_TIER1 = {
    "who.int": "World Health Organization",
    "cdc.gov": "CDC",
    "nih.gov": "NIH",
    "nlm.nih.gov": "NIH / NLM",
    "ncbi.nlm.nih.gov": "NCBI / NLM",
    "pubmed.ncbi.nlm.nih.gov": "PubMed / NLM",
    "medlineplus.gov": "MedlinePlus / NLM",
    "cancer.gov": "National Cancer Institute",
    "fda.gov": "US FDA",
    "ema.europa.eu": "European Medicines Agency",
    "ecdc.europa.eu": "ECDC",
    "nice.org.uk": "NICE",
    "nhs.uk": "NHS",
    "cochranelibrary.com": "Cochrane",
    "cochrane.org": "Cochrane",
    "ahrq.gov": "AHRQ",
    "uspreventiveservicestaskforce.org": "USPSTF",
    "rki.de": "Robert Koch Institute",
    "awmf.org": "AWMF (German guidelines)",
    "bfarm.de": "BfArM",
    "canada.ca": "Health Canada",
    "health.gov.au": "Australian Department of Health",
    "europepmc.org": "Europe PMC",
}
_TIER2 = {
    "escardio.org": "European Society of Cardiology",
    "heart.org": "American Heart Association",
    "ahajournals.org": "AHA Journals",
    "acc.org": "American College of Cardiology",
    "diabetes.org": "American Diabetes Association",
    "diabetesjournals.org": "ADA Journals",
    "kdigo.org": "KDIGO",
    "esmo.org": "ESMO",
    "asco.org": "ASCO",
    "acog.org": "ACOG",
    "aap.org": "American Academy of Pediatrics",
    "aafp.org": "American Academy of Family Physicians",
    "acponline.org": "American College of Physicians",
    "acpjournals.org": "ACP Journals",
    "idsociety.org": "IDSA",
    "thoracic.org": "American Thoracic Society",
    "ersnet.org": "European Respiratory Society",
    "goldcopd.org": "GOLD",
    "ginasthma.org": "GINA",
    "gastro.org": "American Gastroenterological Association",
    "aasld.org": "AASLD",
    "eular.org": "EULAR",
    "rheumatology.org": "American College of Rheumatology",
    "nejm.org": "New England Journal of Medicine",
    "thelancet.com": "The Lancet",
    "jamanetwork.com": "JAMA Network",
    "bmj.com": "BMJ",
    "nature.com": "Nature Portfolio",
    "sciencedirect.com": "ScienceDirect (Elsevier)",
    "link.springer.com": "Springer",
    "onlinelibrary.wiley.com": "Wiley",
    "academic.oup.com": "Oxford Academic",
    "pmc.ncbi.nlm.nih.gov": "PubMed Central",
    "esc.org": "ESC",
    "wfns.org": "WFNS",
    "ilae.org": "ILAE",
    "aan.com": "American Academy of Neurology",
    "eso-stroke.org": "European Stroke Organisation",
    "strokeassociation.org": "American Stroke Association",
}
_TIER3 = {
    "mayoclinic.org": "Mayo Clinic",
    "clevelandclinic.org": "Cleveland Clinic",
    "hopkinsmedicine.org": "Johns Hopkins Medicine",
    "msdmanuals.com": "MSD Manuals",
    "uptodate.com": "UpToDate",
    "medscape.com": "Medscape",
    "statpearls.com": "StatPearls",
    "radiopaedia.org": "Radiopaedia",
    "aafp.org/pubs": "AAFP",
    "ebmconsult.com": "EBM Consult",
}
_TIER4 = {
    "webmd.com": "WebMD",
    "healthline.com": "Healthline",
    "verywellhealth.com": "Verywell Health",
    "wikipedia.org": "Wikipedia",
    "drugs.com": "Drugs.com",
    "medicalnewstoday.com": "Medical News Today",
}

_TIER_SCORE = {1: 1.0, 2: 0.85, 3: 0.65, 4: 0.35, 5: 0.15}


def domain_of(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""
    return host[4:] if host.startswith("www.") else host


def _match(host: str, table: dict[str, str]) -> str | None:
    for dom, label in table.items():
        d = dom.split("/")[0]
        if host == d or host.endswith("." + d):
            return label
    return None


def classify_domain(url: str) -> tuple[int, float, str]:
    """Return (tier 1..5, authority score, publisher label)."""
    host = domain_of(url)
    if not host:
        return 5, _TIER_SCORE[5], ""
    for tier, table in ((1, _TIER1), (2, _TIER2), (3, _TIER3), (4, _TIER4)):
        label = _match(host, table)
        if label:
            return tier, _TIER_SCORE[tier], label
    # generic institutional patterns
    if host.endswith(".gov") or re.search(r"\.gov\.[a-z]{2}$", host) or host.endswith(".gob.es"):
        return 1, 0.9, host
    if host.endswith(".edu") or re.search(r"\.ac\.[a-z]{2}$", host) or host.endswith(".edu.au"):
        return 3, 0.6, host
    return 5, _TIER_SCORE[5], host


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
    host = domain_of(url)
    if "ncbi.nlm.nih.gov" in host and "/books/" in url:
        return "textbook"
    if any(h in host for h in ("msdmanuals.com", "statpearls.com", "uptodate.com")):
        return "textbook"
    if any(h in host for h in ("who.int", "cdc.gov", "nice.org.uk", "cochrane")):
        return "guideline" if re.search(r"guideline|recommend", text + url.lower()) else "educational"
    if any(h in host for h in ("fda.gov", "ema.europa.eu")):
        return "drug_label"
    if "review" in text:
        return "review"
    return "other"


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
