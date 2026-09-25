"""REAL end-to-end tests: real primary LLM (xAI Grok when XAI_API_KEY is set, otherwise the configured provider), real PubMed / Europe PMC,
real RAG over the seeded knowledge base. No mocks. Run with:  ANATOVA_LIVE=1 pytest -m live -s
"""

from __future__ import annotations

import re
import time

import pytest

from app.ai import router as llm
from app.ai.providers import PROVIDERS, ChatMessage
from app.ai.safety import DOI_RE, PMID_RE
from app.core.config import settings
from app.research import literature

pytestmark = pytest.mark.live

LATENCY: dict[str, float] = {}


def _chat(client, user, message, **extra):
    t0 = time.monotonic()
    r = client.post("/api/chat", headers=user["headers"], json={"message": message, **extra})
    dt = time.monotonic() - t0
    assert r.status_code == 200, r.text
    return r.json()["message"], dt


def test_primary_provider_is_configured_and_grok_first_when_key_present():
    llm.registry.reset()
    chain = llm.registry.candidates("reasoning")
    assert chain, "no LLM provider is configured"
    expected = "xai" if settings.XAI_API_KEY else chain[0].provider
    assert chain[0].provider == expected
    assert all(c.provider != "ollama" for c in chain[:1])  # local model is never the primary
    print("\nprimary:", chain[0].provider, chain[0].model)


def test_real_api_connection_and_model_discovery():
    llm.registry.reset()
    primary = llm.registry.candidates("reasoning")[0]
    models, err = llm.registry.models(primary.provider, force=True)
    assert models and not err, err
    for role in llm.ROLES:
        assert llm.registry.candidates(role), f"no model for role {role}"
    t0 = time.monotonic()
    res = PROVIDERS[primary.provider].generate(primary.model, [ChatMessage("user", "Reply with the single word: ready")], max_tokens=60, temperature=0)
    LATENCY["ping"] = time.monotonic() - t0
    assert "ready" in res.text.lower()
    assert settings.GROQ_API_KEY not in res.text if settings.GROQ_API_KEY else True


def test_simple_medical_question_is_grounded_and_correct(client, premium):
    msg, dt = _chat(client, premium, "What is the first-line treatment for anaphylaxis and where is it injected?")
    LATENCY["simple_question"] = dt
    assert re.search(r"adrenaline|epinephrine", msg["content"], re.I) and re.search(r"thigh", msg["content"], re.I)
    assert msg["meta"]["source_verified"] and msg["citations"]
    assert all(c["title"] for c in msg["citations"])
    assert msg["provider"] != "ollama"
    assert dt < 90


def test_difficult_medical_reasoning_uses_strong_model(client, premium):
    msg, dt = _chat(
        client, premium,
        "A 64-year-old man with inferior STEMI becomes hypotensive (82/50) with clear lungs and raised JVP. Explain the haemodynamic problem, why nitrates and diuretics are dangerous, and the most appropriate next step.",
    )
    LATENCY["reasoning"] = dt
    text = msg["content"]
    assert re.search(r"right[- ]ventric|RV", text, re.I) and re.search(r"fluid|saline|volume", text, re.I) and re.search(r"preload", text, re.I)
    assert msg["meta"]["role"] == "reasoning"
    assert dt < 90


def test_rag_uses_local_knowledge_base_with_traceable_sources(client, premium):
    msg, _ = _chat(client, premium, "Which drugs reduce mortality in heart failure with reduced ejection fraction?")
    assert re.search(r"beta|mineralocorticoid|spironolactone|SGLT2|ACE", msg["content"], re.I)
    ids = {c["id"] for c in msg["citations"]}
    assert ids
    for c in msg["citations"]:  # every source is a real stored record (seed KB or PubMed/Europe PMC), never model-invented
        assert c["origin"] in ("seed", "pubmed", "europepmc", "web", "upload", "admin")
        if c["origin"] in ("pubmed", "europepmc"):
            assert c["pmid"] or c["doi"] or c["url"]


def test_pubmed_returns_real_records_with_metadata():
    recs = literature.pubmed_search("anaphylaxis adrenaline guideline", max_results=5, high_evidence_only=True)
    assert recs
    r = recs[0]
    assert r.pmid.isdigit() and r.title and r.abstract and r.published_date[:4].isdigit() and r.url.startswith("https://pubmed.ncbi.nlm.nih.gov/")
    assert any(x.evidence_type in ("guideline", "systematic_review", "meta_analysis", "rct") for x in recs)


def test_europe_pmc_returns_real_records():
    recs = literature.europepmc_search("anaphylaxis epinephrine", max_results=5)
    assert recs and all(r.title and r.abstract and (r.pmid or r.pmcid or r.doi) for r in recs)
    assert all(r.origin == "europepmc" for r in recs)


def test_research_mode_pulls_pubmed_and_never_fabricates_references(client, premium):
    r = client.post("/api/research", headers=premium["headers"], json={"query": "Give the PMID and DOI of the landmark trial supporting adrenaline in anaphylaxis, and the guideline names."})
    assert r.status_code == 200, r.text
    data = r.json()
    LATENCY["research"] = data["diagnostics"]["timings"]["total"] / 1000
    assert data["sources"]
    assert any(s["origin"] in ("pubmed", "europepmc") for s in data["sources"]), "live literature was not used"
    allowed_pmids = {s["pmid"] for s in data["sources"] if s["pmid"]}
    allowed_dois = {s["doi"].lower() for s in data["sources"] if s["doi"]}
    for m in PMID_RE.finditer(data["answer"]):
        assert m.group(1) in allowed_pmids, f"fabricated PMID {m.group(1)}"
    for m in DOI_RE.finditer(data["answer"]):
        assert m.group(0).rstrip(".,;)").lower() in allowed_dois, f"fabricated DOI {m.group(0)}"
    valid_markers = {s["marker"] for s in data["sources"]}
    assert {int(x) for x in re.findall(r"\[S(\d+)\]", data["answer"])} <= valid_markers
    assert data["groups"] and data["evidence"]


def test_arabic_question_gets_arabic_answer_with_valid_citations(client, premium):
    msg, dt = _chat(client, premium, "ما هو العلاج الأول لصدمة الحساسية المفرطة وأين يُحقن؟")
    LATENCY["arabic"] = dt
    text = msg["content"]
    arabic = sum("؀" <= c <= "ۿ" for c in text)
    assert arabic > 0.5 * sum(c.isalpha() for c in text), "answer is not predominantly Arabic"
    assert re.search(r"أدرينالين|الأدرينالين|إبينفرين|الإبينفرين|ادرينالين", text)
    assert re.search(r"\[S\d+\]", text) and msg["citations"]


def test_english_question_gets_english_answer(client, premium):
    msg, _ = _chat(client, premium, "Explain how metformin works and its main contraindication.")
    assert re.search(r"lactic acidosis|renal|kidney", msg["content"], re.I)
    assert sum("؀" <= c <= "ۿ" for c in msg["content"]) == 0


def test_failed_primary_degrades_gracefully_with_a_real_401(client, premium, monkeypatch):
    """A genuinely rejected key (real HTTP 401 from the provider) must not crash the app: the router falls back / degrades."""
    chain = llm.registry.candidates("reasoning")
    primary = chain[0].provider
    real_key = getattr(settings, f"{primary.upper()}_API_KEY")
    monkeypatch.setattr(settings, f"{primary.upper()}_API_KEY", "gsk_invalid" + "0" * 40 if primary == "groq" else "xai-invalid" + "0" * 40)
    llm.registry.reset()
    msg, dt = _chat(client, premium, "What is the antidote for paracetamol overdose?")
    assert msg["content"].strip()
    assert msg["provider"] != primary or msg["provider"] == "extractive"
    assert msg["meta"].get("degraded") in (None, "no_llm")
    assert real_key not in msg["content"]
    print("\nfallback path:", msg["provider"], f"{dt:.1f}s")
    monkeypatch.setattr(settings, f"{primary.upper()}_API_KEY", real_key)
    llm.registry.reset()


def test_api_key_never_appears_in_api_responses_or_audit(client, admin, premium):
    keys = [k for k in (settings.XAI_API_KEY, settings.GROQ_API_KEY) if k]
    _chat(client, premium, "What is sepsis?")
    blobs = [
        client.get("/api/ai/status", headers=premium["headers"]).text,
        client.get("/api/admin/ai/health?refresh=true", headers=admin["headers"]).text,
        client.get("/api/admin/audit-logs?limit=200", headers=admin["headers"]).text,
        client.get("/api/admin/analytics", headers=admin["headers"]).text,
        client.get("/api/conversations", headers=premium["headers"]).text,
    ]
    for key in keys:
        assert all(key not in b for b in blobs)


def test_latency_report():
    print("\nLATENCY (s):", {k: round(v, 1) for k, v in LATENCY.items()})
    assert LATENCY
