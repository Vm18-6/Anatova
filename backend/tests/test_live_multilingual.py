"""REAL multilingual tests: real PubMed / Europe PMC / OpenAlex / WHO IRIS, the real multilingual embedding model (Ollama bge-m3) and the
real LLM. No mocks. Run with:  ANATOVA_LIVE=1 pytest -m live tests/test_live_multilingual.py -s
"""

from __future__ import annotations

import re

import httpx
import numpy as np
import pytest

from app.ai.embeddings import Embedder, normalize
from app.ai.providers import PROVIDERS
from app.core.config import settings
from app.research import connectors, literature
from app.research.engine import ResearchOptions, run_research

pytestmark = pytest.mark.live


@pytest.fixture(autouse=True)
def _live_search_settings(monkeypatch):
    monkeypatch.setattr(settings, "SEARCH_ENABLE_PUBMED", True)
    monkeypatch.setattr(settings, "SEARCH_ENABLE_EUROPEPMC", True)
    monkeypatch.setattr(settings, "SEARCH_ENABLE_OPENALEX", True)
    monkeypatch.setattr(settings, "SEARCH_ENABLE_WHO_IRIS", True)
    connectors.reset_breakers()


def test_multilingual_embedder_matches_the_same_concept_across_languages():
    if not PROVIDERS["ollama"].configured():
        pytest.skip("Ollama not reachable")
    try:
        models = [m["id"] for m in PROVIDERS["ollama"].list_models()]
    except Exception:  # noqa: BLE001
        pytest.skip("Ollama not reachable")
    if not any(m.startswith("bge-m3") for m in models):
        pytest.skip("bge-m3 is not installed (ollama pull bge-m3)")
    emb = Embedder("ollama", next(m for m in models if m.startswith("bge-m3")))
    assert emb.multilingual
    docs = ["Acute appendicitis is inflammation of the appendix; appendectomy is the standard treatment.", "Hypertension is defined as blood pressure above 140/90 mmHg.", "Type 2 diabetes is managed with metformin and lifestyle changes."]
    queries = ["التهاب الزائدة الدودية الحاد: التشخيص", "Therapie der akuten Appendizitis", "Лечение острого аппендицита"]
    d = emb.embed(docs)
    q = emb.embed(queries, task="query")
    for i, text in enumerate(queries):
        sims = q[i] @ normalize(d).T
        assert int(np.argmax(sims)) == 0, (text, sims)


def test_europepmc_returns_german_language_records_with_language_metadata():
    recs = literature.europepmc_search("Appendizitis Therapie", lang="de", max_results=5)
    assert recs, "Europe PMC returned nothing for a German query"
    assert all(r.language == "de" for r in recs)
    assert all(r.abstract and (r.pmid or r.doi) for r in recs)


def test_pubmed_language_filter_returns_only_that_language():
    recs = literature.pubmed_search("appendicitis", lang="ru", max_results=5)
    assert recs and all(r.language == "ru" for r in recs)


def test_who_iris_returns_arabic_documents():
    recs = connectors.who_iris_search("السكري", lang="ar", max_results=5)
    assert recs, "WHO IRIS returned no Arabic document with an abstract"
    assert all(r.origin == "who_iris" and r.publisher == "World Health Organization" and r.url.startswith("https://iris.who.int/") for r in recs)
    assert any(re.search(r"[؀-ۿ]", r.title) for r in recs)


def test_openalex_returns_russian_articles_or_reports_its_rate_limit():
    try:
        recs = connectors.openalex_search("артериальная гипертония лечение", lang="ru", max_results=5)
    except httpx.HTTPError as e:
        pytest.skip(f"OpenAlex unavailable: {e}")
    if not recs and connectors._blocked("openalex"):
        pytest.skip("OpenAlex daily credit budget exhausted (set OPENALEX_API_KEY)")
    assert recs and all(r.language == "ru" and r.doi and r.abstract for r in recs)


@pytest.mark.parametrize(
    "question,lang,answer_pattern",
    [
        ("Therapie der akuten Appendizitis", "de", r"[Aa]ppendektomie|[Aa]ntibiotik|[Tt]herapie"),
        ("أعراض التهاب الزائدة الدودية", "ar", r"[؀-ۿ]{4,}"),
        ("лечение острого аппендицита у взрослых", "ru", r"аппендэктом|антибиотик|лечени"),
    ],
)
def test_research_in_each_language_returns_real_cited_sources_in_that_language(db, question, lang, answer_pattern):
    res = run_research(db, question, ResearchOptions(mode="research", language=lang, allow_live=True, plan_tier="PREMIUM"))
    assert res["plan"]["variants"][0]["text"] == question and res["plan"]["variants"][0]["lang"] == lang
    assert res["sources"], "no sources retrieved"
    assert re.search(answer_pattern, res["answer"]), res["answer"][:400]
    assert res["source_verified"]
    for s in res["sources"]:
        assert s["title"] and s["source_kind"] != "other" and s["language"]
        if s["origin"] != "seed":  # retrieved sources must be traceable to the original record
            assert s["pmid"] or s["doi"] or s["url"], s
    # every identifier that survived validation belongs to a retrieved source
    known_pmids = {s["pmid"] for s in res["sources"] if s["pmid"]}
    for m in re.findall(r"PMID:?\s*(\d{6,9})", res["answer"]):
        assert m in known_pmids
    assert res["diagnostics"]["retrieval"]["by_source"]
