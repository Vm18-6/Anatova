"""Scientific literature connectors: PubMed (NCBI E-utilities), Europe PMC, and optional web search providers."""

from __future__ import annotations

import logging
import re
import threading
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

import httpx

from app.ai import cache
from app.core.config import settings
from app.core.ssrf import UnsafeURL, safe_fetch
from app.rag.textproc import html_to_text
from app.research.source_ranking import classify_domain, classify_evidence, domain_of

logger = logging.getLogger("anatova.search")

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
LANG_CODES = {"en": "eng", "de": "ger", "ru": "rus", "ar": "ara"}  # PubMed [la] and Europe PMC LANG: use the same ISO 639-2 codes
CODE_TO_LANG = {v: k for k, v in LANG_CODES.items()}
_ISO3_TO_ISO1 = {
    "eng": "en", "ger": "de", "deu": "de", "rus": "ru", "ara": "ar", "dut": "nl", "nld": "nl", "fre": "fr", "fra": "fr", "spa": "es", "ita": "it", "por": "pt",
    "chi": "zh", "zho": "zh", "jpn": "ja", "pol": "pl", "tur": "tr", "swe": "sv", "dan": "da", "nor": "no", "fin": "fi", "cze": "cs", "ces": "cs", "hun": "hu",
    "kor": "ko", "heb": "he", "per": "fa", "fas": "fa", "ukr": "uk", "rum": "ro", "ron": "ro", "gre": "el", "ell": "el", "bul": "bg", "hrv": "hr", "srp": "sr",
}


def iso1(code: str) -> str:
    """Normalise a language code from PubMed / Europe PMC (ISO 639-2, e.g. 'dut') or OpenAlex (ISO 639-1) to two letters."""
    c = (code or "en").strip().lower()
    return _ISO3_TO_ISO1.get(c, c[:2])

_TRANSPORT: httpx.BaseTransport | None = None
_throttle_lock = threading.Lock()
_last_call = [0.0]


def set_transport(t: httpx.BaseTransport | None) -> None:
    global _TRANSPORT
    _TRANSPORT = t


def _client() -> httpx.Client:
    return httpx.Client(timeout=settings.SEARCH_TIMEOUT_SECONDS, transport=_TRANSPORT, headers={"User-Agent": "ANATOVA/2.0"})


def _throttle() -> None:
    """NCBI allows 3 requests/s without an API key, 10/s with one."""
    gap = 0.11 if settings.NCBI_API_KEY else 0.36
    with _throttle_lock:
        wait = _last_call[0] + gap - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        _last_call[0] = time.monotonic()


def _send(client: httpx.Client, method: str, url: str, *, throttle: bool = False, attempts: int = 3, **kw) -> httpx.Response:
    """HTTP call with retry on transient failures (5xx, 429, network errors); raises for other statuses."""
    last: Exception | None = None
    for i in range(attempts):
        if throttle:
            _throttle()
        try:
            r = client.request(method, url, **kw)
            if r.status_code in (429, 500, 502, 503, 504) and i < attempts - 1:
                time.sleep(min(6.0, float(r.headers.get("retry-after", 0) or 0) or 1.2 * (i + 1)))
                continue
            r.raise_for_status()
            return r
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            last = e
            if isinstance(e, httpx.HTTPStatusError) and e.response.status_code < 500 and e.response.status_code != 429:
                raise
            if i < attempts - 1:
                time.sleep(1.2 * (i + 1))
    assert last is not None
    raise last


@dataclass
class LiteratureRecord:
    """A retrieved (never generated) bibliographic record."""

    title: str
    abstract: str = ""
    authors: list[str] = field(default_factory=list)
    journal: str = ""
    published_date: str = ""
    pmid: str = ""
    pmcid: str = ""
    doi: str = ""
    url: str = ""
    pub_types: list[str] = field(default_factory=list)
    language: str = "en"
    origin: str = "pubmed"
    publisher: str = ""
    retracted: bool = False
    full_text: str = ""
    updated_date: str = ""
    country: str = ""
    source_kind: str = ""

    @property
    def evidence_type(self) -> str:
        return classify_evidence(self.pub_types, self.title, self.abstract, self.url)


# ------------------------------------------------------------------------------ PubMed


def _ncbi_params(extra: dict) -> dict:
    p = {"tool": settings.NCBI_TOOL, **extra}
    if settings.NCBI_EMAIL:
        p["email"] = settings.NCBI_EMAIL
    if settings.NCBI_API_KEY:
        p["api_key"] = settings.NCBI_API_KEY
    return p


def _text(el: ET.Element | None) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _pub_date(article: ET.Element) -> str:
    pd = article.find(".//Journal/JournalIssue/PubDate")
    if pd is None:
        pd = article.find(".//ArticleDate")
    if pd is None:
        return ""
    y = _text(pd.find("Year"))
    if not y:
        ml = _text(pd.find("MedlineDate"))
        m = re.search(r"(\d{4})", ml)
        return m.group(1) if m else ""
    mo = _text(pd.find("Month")).lower()[:3]
    mo_n = mo if mo.isdigit() else str(_MONTHS.get(mo, "")) if mo else ""
    d = _text(pd.find("Day"))
    parts = [y] + ([mo_n.zfill(2)] if mo_n else []) + ([d.zfill(2)] if mo_n and d.isdigit() else [])
    return "-".join(parts)


def parse_pubmed_xml(xml_text: str) -> list[LiteratureRecord]:
    if "<!ENTITY" in xml_text:  # PubMed answers declare no entities; one that does is an entity-expansion attack, not a record
        logger.warning("PubMed XML refused: it declares entities")
        return []
    try:
        # entity declarations were refused above and the document comes from NCBI over HTTPS
        root = ET.fromstring(xml_text)  # nosec B314
    except ET.ParseError as e:
        logger.warning("PubMed XML parse error: %s", e)
        return []
    out: list[LiteratureRecord] = []
    for art in root.iter("PubmedArticle"):
        pmid = _text(art.find("./MedlineCitation/PMID"))
        title = _text(art.find(".//Article/ArticleTitle"))
        if not pmid or not title:
            continue
        parts = []
        for at in art.findall(".//Article/Abstract/AbstractText"):
            label = at.get("Label")
            txt = _text(at)
            parts.append(f"{label.title()}: {txt}" if label and label.upper() != "UNLABELLED" else txt)
        authors = []
        for a in art.findall(".//Article/AuthorList/Author"):
            last, ini, coll = _text(a.find("LastName")), _text(a.find("Initials")), _text(a.find("CollectiveName"))
            if coll:
                authors.append(coll)
            elif last:
                authors.append(f"{last} {ini}".strip())
        ids = {i.get("IdType"): _text(i) for i in art.findall(".//PubmedData/ArticleIdList/ArticleId")}
        types = [_text(t) for t in art.findall(".//Article/PublicationTypeList/PublicationType")]
        lang = _text(art.find(".//Article/Language")) or "eng"
        out.append(
            LiteratureRecord(
                title=title.rstrip("."), abstract="\n".join(parts), authors=authors, journal=_text(art.find(".//Article/Journal/Title")),
                published_date=_pub_date(art), pmid=pmid, pmcid=ids.get("pmc", ""), doi=ids.get("doi", ""),
                url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", pub_types=types, language=iso1(lang),
                origin="pubmed", publisher="PubMed / NLM", retracted=any("retract" in t.lower() for t in types),
            )
        )
    return out


def pubmed_search(query: str, *, max_results: int = 8, high_evidence_only: bool = False, years: int | None = None, lang: str | None = None) -> list[LiteratureRecord]:
    """Query PubMed. Results are real records from NCBI; nothing is generated. `lang` restricts to articles written in that language."""
    if not settings.SEARCH_ENABLE_PUBMED or not query.strip():
        return []
    term = f"({query}) AND hasabstract"
    if lang in LANG_CODES:
        term += f" AND {LANG_CODES[lang]}[la]"
    if high_evidence_only:
        term += ' AND (guideline[pt] OR practice guideline[pt] OR systematic[sb] OR meta-analysis[pt] OR randomized controlled trial[pt] OR consensus development conference[pt])'
    if years:
        this_year = time.gmtime().tm_year
        term += f" AND ({this_year - years}:{this_year}[dp])"
    term += " NOT retracted publication[pt] NOT (animals[mh] NOT humans[mh])"  # a medical student asking about DKA is not served a veterinary paper
    ckey = ("pubmed", term, max_results)
    hit = cache.cache_get("search", *ckey)
    if hit is not None:
        return [LiteratureRecord(**r) for r in hit]
    with _client() as c:
        r = _send(c, "GET", f"{EUTILS}/esearch.fcgi", throttle=True, params=_ncbi_params({"db": "pubmed", "term": term, "retmax": max_results, "retmode": "json", "sort": "relevance"}))
        ids = r.json().get("esearchresult", {}).get("idlist", [])
        if not ids:
            cache.cache_set("search", *ckey, value=[], ttl=1800)
            return []
        r2 = _send(c, "POST", f"{EUTILS}/efetch.fcgi", throttle=True, data=_ncbi_params({"db": "pubmed", "id": ",".join(ids), "retmode": "xml"}))
    records = [rec for rec in parse_pubmed_xml(r2.text) if not rec.retracted]
    order = {pid: n for n, pid in enumerate(ids)}
    records.sort(key=lambda x: order.get(x.pmid, 99))
    cache.cache_set("search", *ckey, value=[rec.__dict__ for rec in records], ttl=6 * 3600)
    return records


# ------------------------------------------------------------------------------ Europe PMC


def europepmc_search(query: str, *, max_results: int = 8, lang: str | None = None) -> list[LiteratureRecord]:
    if not settings.SEARCH_ENABLE_EUROPEPMC or not query.strip():
        return []
    q = f"({query}) AND HAS_ABSTRACT:y AND NOT SRC:PPR"
    if lang in LANG_CODES:
        q += f" AND LANG:{LANG_CODES[lang]}"
    ckey = ("epmc", q, max_results)
    hit = cache.cache_get("search", *ckey)
    if hit is not None:
        return [LiteratureRecord(**r) for r in hit]
    with _client() as c:
        r = _send(c, "GET", EUROPEPMC, params={"query": q, "format": "json", "resultType": "core", "pageSize": max_results})  # default order is relevance; an explicit `sort=RELEVANCE` makes the API return 503
    out: list[LiteratureRecord] = []
    for it in r.json().get("resultList", {}).get("result", []):
        title = (it.get("title") or "").rstrip(".")
        abstract = re.sub(r"<[^>]+>", "", it.get("abstractText") or "")
        if not title or not abstract or it.get("source") == "PPR":  # preprints are not peer reviewed; never treat them as evidence
            continue
        pmid, pmcid, doi = it.get("pmid", ""), it.get("pmcid", ""), it.get("doi", "")
        if pmid:
            url = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        elif pmcid:
            url = f"https://europepmc.org/article/PMC/{pmcid}"
        elif doi:
            url = f"https://doi.org/{doi}"
        else:
            url = f"https://europepmc.org/article/{it.get('source', 'MED')}/{it.get('id', '')}"
        types = it.get("pubTypeList", {}).get("pubType", []) or []
        out.append(
            LiteratureRecord(
                title=title, abstract=abstract, authors=[a.strip() for a in (it.get("authorString") or "").rstrip(".").split(",") if a.strip()][:30],
                journal=(it.get("journalInfo", {}).get("journal", {}) or {}).get("title", "") or it.get("journalTitle", ""),
                published_date=it.get("firstPublicationDate") or str(it.get("pubYear") or ""), pmid=pmid, pmcid=pmcid, doi=doi, url=url,
                pub_types=types, origin="europepmc", publisher="Europe PMC", retracted=any("retract" in t.lower() for t in types),
                language=iso1(it.get("language") or "eng"),
                updated_date=(it.get("firstIndexDate") or "")[:10],
            )
        )
    out = [o for o in out if not o.retracted]
    cache.cache_set("search", *ckey, value=[o.__dict__ for o in out], ttl=6 * 3600)
    return out


# ------------------------------------------------------------------------------ web search (optional)


def web_search(query: str, *, max_results: int = 6, lang: str | None = None) -> list[LiteratureRecord]:
    """Web search via Tavily or Brave, restricted to authoritative domains for the query language. Requires an API key."""
    provider = settings.SEARCH_PROVIDER.lower()
    if provider == "tavily" and settings.TAVILY_API_KEY:
        return _tavily(query, max_results, lang)
    if provider == "brave" and settings.BRAVE_API_KEY:
        return _brave(query, max_results, lang)
    return []


def trusted_search_domains(lang: str | None, limit: int | None = None) -> list[str]:
    """Registry domains (tier 1-2) usable for site-restricted search: those publishing in `lang`, then the international ones."""
    from app.research.source_registry import trusted_domains

    own = trusted_domains(lang, max_tier=2) if lang and lang != "en" else []
    intl = [d for d in trusted_domains("en", max_tier=2) if d not in own]
    merged = own + intl
    return merged[:limit] if limit else merged


def _tavily(query: str, n: int, lang: str | None = None) -> list[LiteratureRecord]:
    body = {"query": query, "max_results": n, "search_depth": "advanced", "include_raw_content": True}
    if not settings.ALLOW_UNTRUSTED_WEB_SOURCES:
        body["include_domains"] = trusted_search_domains(lang)
    with _client() as c:
        r = c.post("https://api.tavily.com/search", json=body, headers={"Authorization": f"Bearer {settings.TAVILY_API_KEY}"})
        r.raise_for_status()
    out = []
    for it in r.json().get("results", []):
        url = it.get("url", "")
        tier, _, publisher = classify_domain(url)
        if tier > 3 and not settings.ALLOW_UNTRUSTED_WEB_SOURCES:
            continue
        text = it.get("raw_content") or it.get("content") or ""
        out.append(LiteratureRecord(title=it.get("title", url), abstract=text[:20000], url=url, origin="web", publisher=publisher or domain_of(url), published_date=(it.get("published_date") or "")[:10], language=lang or "en"))
    return out


def _brave(query: str, n: int, lang: str | None = None) -> list[LiteratureRecord]:
    q = query
    if not settings.ALLOW_UNTRUSTED_WEB_SOURCES:
        q += " (" + " OR ".join(f"site:{d}" for d in trusted_search_domains(lang, 14)) + ")"
    with _client() as c:
        r = c.get("https://api.search.brave.com/res/v1/web/search", params={"q": q, "count": n}, headers={"X-Subscription-Token": settings.BRAVE_API_KEY, "Accept": "application/json"})
        r.raise_for_status()
    out = []
    for it in r.json().get("web", {}).get("results", []):
        url = it.get("url", "")
        tier, _, publisher = classify_domain(url)
        if tier > 3 and not settings.ALLOW_UNTRUSTED_WEB_SOURCES:
            continue
        try:
            page = safe_fetch(url)
        except (UnsafeURL, httpx.HTTPError) as e:
            logger.info("skip %s: %s", url, e)
            continue
        text, title = html_to_text(page.text) if "html" in page.content_type else (page.text, "")
        out.append(LiteratureRecord(title=title or it.get("title", url), abstract=text[:20000], url=page.url, origin="web", publisher=publisher or domain_of(url), published_date=(it.get("page_age") or "")[:10], language=lang or "en"))
    return out
