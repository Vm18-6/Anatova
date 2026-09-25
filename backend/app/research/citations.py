"""Citation validation: every reference in an answer must trace back to a source that was actually retrieved."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.ai.safety import DOI_RE, PMID_RE, URL_RE
from app.rag.textproc import tokenize

MARKER_RE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S\d+)*)\]", re.I)
LOOSE_MARKER_RE = re.compile(r"\[(?:S|s|Source |source )?(\d{1,2})\]")
AUTHOR_YEAR_RE = re.compile(r"\(([A-Z][A-Za-z'\-]+)(?: et al\.?| and [A-Z][A-Za-z'\-]+| & [A-Z][A-Za-z'\-]+)?,? ((?:19|20)\d{2})[a-z]?\)")
REMOVED = "[unverified reference removed]"


@dataclass
class ValidationReport:
    text: str
    cited_markers: list[int] = field(default_factory=list)
    invalid_markers: list[str] = field(default_factory=list)
    removed_identifiers: list[str] = field(default_factory=list)
    uncited_sources: list[int] = field(default_factory=list)
    claim_sentences: int = 0
    cited_sentences: int = 0
    weakly_supported: list[str] = field(default_factory=list)

    @property
    def coverage(self) -> float:
        return round(self.cited_sentences / self.claim_sentences, 3) if self.claim_sentences else 1.0

    @property
    def clean(self) -> bool:
        return not self.invalid_markers and not self.removed_identifiers

    def summary(self) -> dict:
        return {
            "cited_markers": self.cited_markers,
            "invalid_markers_removed": self.invalid_markers,
            "unverified_identifiers_removed": self.removed_identifiers,
            "uncited_sources": self.uncited_sources,
            "citation_coverage": self.coverage,
            "weakly_supported_claims": self.weakly_supported[:5],
            "clean": self.clean,
        }


_BRACKET_VARIANTS = re.compile(r"[【［〖〔⦗](?:\s*(?:S|source|Source)\s*\d+(?:\s*[,;،]\s*(?:S|source|Source)?\s*\d+)*\s*)[】］〗〕⦘]|[(（]\s*S\d+(?:\s*[,;]\s*S\d+)*\s*[)）]|\[\s*(?:S|Source|source)\s+(\d+(?:\s*[,;]\s*\d+)*)\s*\]")


def _canonical_marker(m: re.Match) -> str:
    nums = re.findall(r"\d+", m.group(0))
    return "".join(f"[S{n}]" for n in nums)


def _normalize_loose(text: str, valid: set[int]) -> str:
    """Canonicalise marker variants models emit (【S3】, (S3), [S 3], [1]) into '[S3]' when they map to a real source."""
    text = _BRACKET_VARIANTS.sub(_canonical_marker, text)
    return LOOSE_MARKER_RE.sub(lambda m: f"[S{m.group(1)}]" if int(m.group(1)) in valid else m.group(0), text)


def validate_citations(text: str, sources: dict[int, dict], passages_by_marker: dict[int, str] | None = None) -> ValidationReport:
    """
    sources: marker -> {"title","authors","published_date","url","doi","pmid"} for retrieved sources only.
    Removes markers, URLs, DOIs, PMIDs and author-year citations not backed by a retrieved source.
    """
    valid = set(sources)
    text = _normalize_loose(text, valid)
    rep = ValidationReport(text=text)

    # allowed identifiers
    allowed_urls = {s.get("url", "").rstrip("/").lower() for s in sources.values() if s.get("url")}
    allowed_dois = {s.get("doi", "").lower() for s in sources.values() if s.get("doi")}
    allowed_pmids = {s.get("pmid", "") for s in sources.values() if s.get("pmid")}
    surnames_years = set()
    for s in sources.values():
        year = (s.get("published_date") or "")[:4]
        for a in s.get("authors", []) or []:
            surnames_years.add((a.split()[0].lower(), year))

    def fix_marker(m: re.Match) -> str:
        ids = [int(x[1:]) for x in re.split(r"\s*[,;]\s*", m.group(1).upper())]
        good = [i for i in ids if i in valid]
        bad = [f"S{i}" for i in ids if i not in valid]
        rep.invalid_markers.extend(bad)
        return "".join(f"[S{i}]" for i in good)

    text = MARKER_RE.sub(fix_marker, text)

    def fix_url(m: re.Match) -> str:
        u = m.group(0).rstrip(".,;")
        if u.rstrip("/").lower() in allowed_urls or any(u.lower().startswith(a) for a in allowed_urls if a):
            return m.group(0)
        rep.removed_identifiers.append(u)
        return REMOVED

    def fix_doi(m: re.Match) -> str:
        d = m.group(0).rstrip(".,;)").lower()
        if d in allowed_dois:
            return m.group(0)
        rep.removed_identifiers.append(d)
        return REMOVED

    def fix_pmid(m: re.Match) -> str:
        if m.group(1) in allowed_pmids:
            return m.group(0)
        rep.removed_identifiers.append(f"PMID {m.group(1)}")
        return REMOVED

    def fix_author_year(m: re.Match) -> str:
        if (m.group(1).lower(), m.group(2)) in surnames_years:
            return m.group(0)
        rep.removed_identifiers.append(m.group(0))
        return ""

    # URLs first (DOIs inside allowed URLs stay because the URL is skipped by design)
    protected: list[str] = []

    def protect(m: re.Match) -> str:
        out = fix_url(m)
        if out != REMOVED:
            protected.append(m.group(0))
            return f"\x00{len(protected) - 1}\x00"
        return out

    text = URL_RE.sub(protect, text)
    text = DOI_RE.sub(fix_doi, text)
    text = PMID_RE.sub(fix_pmid, text)
    text = AUTHOR_YEAR_RE.sub(fix_author_year, text)
    text = re.sub(r"\x00(\d+)\x00", lambda m: protected[int(m.group(1))], text)
    text = re.sub(r"\s+([.,;])", r"\1", text)

    cited = sorted({int(x) for m in MARKER_RE.finditer(text) for x in re.findall(r"S(\d+)", m.group(1), re.I)})
    rep.cited_markers = cited
    rep.uncited_sources = sorted(valid - set(cited))
    rep.text = text

    # claim coverage & lexical support
    for sent in _claim_sentences(text):
        rep.claim_sentences += 1
        markers = [int(x) for m in MARKER_RE.finditer(sent) for x in re.findall(r"S(\d+)", m.group(1), re.I)]
        if not markers:
            continue
        rep.cited_sentences += 1
        if passages_by_marker:
            stoks = set(tokenize(MARKER_RE.sub("", sent)))
            if len(stoks) >= 5:
                best = max((len(stoks & set(tokenize(passages_by_marker.get(i, "")))) / len(stoks) for i in markers), default=0.0)
                if best < 0.2:
                    rep.weakly_supported.append(sent.strip()[:200])
    return rep


def _claim_sentences(text: str) -> list[str]:
    """Sentences that plausibly assert something (skip headings, list labels, disclaimers, questions)."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", "|", ">", "---", "_", "*This", "**If this")) or line.endswith("?"):
            continue
        line = re.sub(r"^[-*\d.)\s]+", "", line)
        for s in re.split(r"(?<=[.!?])\s+", line):
            if len(s.split()) >= 7:
                out.append(s)
    return out
