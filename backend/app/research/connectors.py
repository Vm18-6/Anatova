"""Additional real literature connectors for multilingual medicine: OpenAlex (scholarly works incl. Russian journals) and WHO IRIS.

Both APIs are public and keyless. Records are always retrieved, never generated. Sources without a documented public
search API (AWMF, RKI, BfArM, the Russian Ministry of Health portal, national ministries) are reached either through
site-restricted web search (`literature.web_search`) or by importing a specific official document URL (`import_document_url`).
"""

from __future__ import annotations

import logging
import re
import threading
import time

import httpx

from app.ai import cache
from app.core.config import settings
from app.core.ssrf import safe_fetch
from app.rag.textproc import html_to_text
from app.research.literature import LiteratureRecord, _client, _send
from app.research.source_ranking import classify_evidence
from app.research.source_registry import classify_source

logger = logging.getLogger("anatova.search")

OPENALEX = "https://api.openalex.org/works"
WHO_IRIS = "https://iris.who.int/server/api/discover/search/objects"
_MEDICINE_FIELD = "27"  # OpenAlex topic taxonomy: field 27 = Medicine

_blocked_until: dict[str, float] = {}
_block_lock = threading.Lock()


def _blocked(name: str) -> bool:
    with _block_lock:
        return _blocked_until.get(name, 0.0) > time.monotonic()


def _block(name: str, seconds: float) -> None:
    with _block_lock:
        _blocked_until[name] = time.monotonic() + seconds


def reset_breakers() -> None:
    with _block_lock:
        _blocked_until.clear()


def _get_json(name: str, url: str, params: dict) -> dict | None:
    """One GET without retries. A 429 (daily credit budget or burst limit) opens a breaker so later requests skip the connector instantly."""
    if _blocked(name):
        return None
    try:
        with _client() as c:
            r = _send(c, "GET", url, params=params, attempts=1)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 429:
            wait = float(e.response.headers.get("retry-after", 0) or 0)
            _block(name, min(3600.0, wait) if wait else 600.0)
            logger.warning("%s rate limit reached; skipping it for a while (set the connector's API key for a higher quota)", name)
            return None
        raise
    return r.json()


# ------------------------------------------------------------------------------ OpenAlex


def _abstract_from_inverted_index(inv: dict | None) -> str:
    if not inv:
        return ""
    slots: dict[int, str] = {}
    for word, positions in inv.items():
        for p in positions:
            slots[p] = word
    return " ".join(slots[i] for i in sorted(slots))


def parse_openalex(payload: dict) -> list[LiteratureRecord]:
    out: list[LiteratureRecord] = []
    for w in payload.get("results", []):
        title = (w.get("title") or w.get("display_name") or "").strip().rstrip(".")
        abstract = _abstract_from_inverted_index(w.get("abstract_inverted_index"))
        if not title or len(abstract) < 60 or w.get("is_retracted"):
            continue
        loc = w.get("primary_location") or {}
        src = loc.get("source") or {}
        if src.get("type") == "repository":  # preprint servers and institutional repositories: not peer-reviewed venues
            continue
        doi = re.sub(r"^https?://doi\.org/", "", w.get("doi") or "", flags=re.I)
        ids = w.get("ids") or {}
        pmid = (ids.get("pmid") or "").rstrip("/").rsplit("/", 1)[-1]
        pmcid = (ids.get("pmcid") or "").rstrip("/").rsplit("/", 1)[-1]
        url = f"https://doi.org/{doi}" if doi else (loc.get("landing_page_url") or "")
        if not url:
            continue
        journal = src.get("display_name") or ""
        wtype = w.get("type") or ""
        out.append(
            LiteratureRecord(
                title=title, abstract=abstract, authors=[a["author"]["display_name"] for a in (w.get("authorships") or [])[:30] if a.get("author")],
                journal=journal, published_date=w.get("publication_date") or str(w.get("publication_year") or ""), pmid=pmid, pmcid=pmcid, doi=doi, url=url,
                pub_types=[wtype] if wtype else [], language=(w.get("language") or "en")[:2], origin="openalex",
                publisher=src.get("host_organization_name") or journal, updated_date=(w.get("updated_date") or "")[:10],
            )
        )
    return out


_OA_SYNTAX = re.compile(r"[?*\"()\[\]{}<>~^\\]")


def openalex_query(query: str) -> str:
    """OpenAlex reads ? and * as wildcards (HTTP 400 "Wildcards require exact search" for any question ending in ?) and quotes, brackets and the capitalised
    AND / OR / NOT as operators: a natural-language question must reach it as plain words."""
    plain = _OA_SYNTAX.sub(" ", query)
    plain = re.sub(r"\b(AND|OR|NOT)\b", lambda m: m.group(1).lower(), plain)
    return re.sub(r"\s+", " ", plain).strip()


def openalex_search(query: str, *, lang: str | None = None, max_results: int = 6) -> list[LiteratureRecord]:
    """Medicine-field scholarly articles/reviews with abstracts, optionally restricted to one language."""
    query = openalex_query(query)
    if not settings.SEARCH_ENABLE_OPENALEX or not query:
        return []
    flt = [f"primary_topic.field.id:{_MEDICINE_FIELD}", "has_abstract:true", "type:article|review"]
    if lang:
        flt.append(f"language:{lang}")
    params = {
        "search": query, "filter": ",".join(flt), "per-page": max_results,
        "select": "id,title,display_name,language,doi,publication_date,publication_year,type,ids,primary_location,abstract_inverted_index,authorships,is_retracted,updated_date",
    }
    if settings.OPENALEX_API_KEY:
        params["api_key"] = settings.OPENALEX_API_KEY
    elif settings.OPENALEX_EMAIL or settings.NCBI_EMAIL:
        params["mailto"] = settings.OPENALEX_EMAIL or settings.NCBI_EMAIL  # OpenAlex "polite pool"
    ckey = ("openalex", query, lang or "", max_results)
    hit = cache.cache_get("search", *ckey)
    if hit is not None:
        return [LiteratureRecord(**r) for r in hit]
    payload = _get_json("openalex", OPENALEX, params)
    if payload is None:
        return []
    out = parse_openalex(payload)
    cache.cache_set("search", *ckey, value=[o.__dict__ for o in out], ttl=6 * 3600)
    return out


# ------------------------------------------------------------------------------ WHO IRIS (DSpace 7)


def _first(md: dict, key: str) -> str:
    vals = md.get(key) or []
    return (vals[0].get("value") or "").strip() if vals else ""


def parse_who_iris(payload: dict, lang: str | None = None) -> list[LiteratureRecord]:
    out: list[LiteratureRecord] = []
    objs = (payload.get("_embedded", {}).get("searchResult", {}).get("_embedded", {}).get("objects")) or []
    for o in objs:
        item = (o.get("_embedded") or {}).get("indexableObject") or {}
        md = item.get("metadata") or {}
        title = _first(md, "dc.title")
        abstract = _first(md, "dc.description.abstract") or _first(md, "dc.description")
        url = _first(md, "dc.identifier.uri")
        if not title or not url or len(abstract) < 80:
            continue
        langs = [(v.get("value") or "").lower() for v in md.get("dc.language.iso", [])]
        doc_lang = lang if lang and lang in langs else (langs[0] if langs else "en")
        dtype = _first(md, "dc.type")
        authors = [v["value"] for v in (md.get("dc.contributor.author") or md.get("dc.contributor.corporateauthor") or [])[:20] if v.get("value")]
        out.append(
            LiteratureRecord(
                title=title.rstrip("."), abstract=abstract, authors=authors, journal="WHO IRIS", published_date=_first(md, "dc.date.issued")[:10], url=url,
                pub_types=[dtype] if dtype else [], language=doc_lang, origin="who_iris", publisher="World Health Organization",
                doi=_first(md, "dc.identifier.doi").replace("https://doi.org/", ""), country="", source_kind="government",
            )
        )
    return out


def who_iris_search(query: str, *, lang: str | None = None, max_results: int = 5) -> list[LiteratureRecord]:
    """WHO publications (guidelines, technical documents) with an abstract; `lang` keeps documents available in that language."""
    if not settings.SEARCH_ENABLE_WHO_IRIS or not query.strip():
        return []
    params: dict = {"query": query, "size": max_results * 2, "dsoType": "item"}
    if lang:
        params["f.language"] = f"{lang},equals"
    ckey = ("who_iris", query, lang or "", max_results)
    hit = cache.cache_get("search", *ckey)
    if hit is not None:
        return [LiteratureRecord(**r) for r in hit]
    payload = _get_json("who_iris", WHO_IRIS, params)
    if payload is None:
        return []
    out = parse_who_iris(payload, lang)[:max_results]
    cache.cache_set("search", *ckey, value=[o.__dict__ for o in out], ttl=6 * 3600)
    return out


# ------------------------------------------------------------------------------ official document importer


def import_document_url(url: str, *, language: str = "", title: str = "") -> LiteratureRecord:
    """Fetch an official web page or PDF through the SSRF-safe fetcher and return it as a record.

    Only authoritative domains (registry tier 1-3) are accepted unless ALLOW_UNTRUSTED_WEB_SOURCES is set; the caller decides
    whether to persist. Raises `UnsafeURL` for private/blocked hosts or non-authoritative domains.
    """
    page = safe_fetch(url, max_bytes=settings.MAX_UPLOAD_MB * 1024 * 1024, allow_pdf=True)
    cls = classify_source(page.url)
    ctype = (page.content_type or "").lower()
    if "pdf" in ctype:
        from app.rag.textproc import FileValidationError, extract_text

        if page.truncated:
            raise ValueError(f"The PDF is larger than {settings.MAX_UPLOAD_MB} MB.")
        try:
            text = extract_text("document.pdf", page.content)
        except FileValidationError as e:
            raise ValueError(str(e)) from e
        page_title = title
    elif "html" in ctype:
        text, page_title = html_to_text(page.text)
        page_title = title or page_title
    else:
        text, page_title = page.text, title
    text = text.strip()
    if len(text) < 200:
        raise ValueError("The document contains too little extractable text.")
    lang = language or _guess_language(text)
    return LiteratureRecord(
        title=(page_title or page.url)[:500], abstract=text[:60000], url=page.url, origin="import", publisher=cls.publisher, language=lang, country=cls.country,
        source_kind=cls.kind, pub_types=[classify_evidence([], page_title or "", text[:600], page.url)],
    )


def _guess_language(text: str) -> str:
    sample = text[:2000]
    if len(re.findall(r"[؀-ۿ]", sample)) > 40:
        return "ar"
    if len(re.findall(r"[Ѐ-ӿ]", sample)) > 40:
        return "ru"
    low = sample.lower()
    if len(re.findall(r"\b(und|der|die|das|nicht|mit|bei|für|ist)\b", low)) > 8:
        return "de"
    return "en"


__all__ = ["openalex_search", "who_iris_search", "import_document_url", "parse_openalex", "parse_who_iris"]
