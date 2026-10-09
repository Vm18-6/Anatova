"""Provider abstraction: xAI Grok, Groq, OpenAI, Gemini, Anthropic, Ollama wire formats, model discovery, routing, fallback, redaction."""

from __future__ import annotations

import json

import httpx
import pytest

from app.ai import providers as prov
from app.ai import router as llm
from app.ai.providers import ChatMessage, ProviderError, redact
from app.ai.router import AIUnavailable, registry
from app.core.config import settings

XAI_KEY = "xai-TESTKEY0123456789abcdefghij"
GROQ_KEY = "gsk_TESTKEY0123456789abcdefghij"


def transport(routes: dict):
    """routes: {(METHOD, path_suffix): (status, json|str, headers?)}; records requests in .calls"""
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        for (method, suffix), spec in routes.items():
            if request.method == method and request.url.path.endswith(suffix):
                status, body = spec[0], spec[1]
                headers = spec[2] if len(spec) > 2 else {}
                if isinstance(body, str):
                    return httpx.Response(status, text=body, headers=headers)
                return httpx.Response(status, json=body, headers=headers)
        return httpx.Response(404, json={"error": {"message": "no route"}})

    t = httpx.MockTransport(handler)
    t.calls = calls  # type: ignore[attr-defined]
    return t


@pytest.fixture(autouse=True)
def _restore_transport():
    yield
    prov.set_transport(None)


# ----------------------------------------------------------------------------- xAI Grok


GROK_MODELS = {"data": [{"id": "grok-3"}, {"id": "grok-3-mini"}, {"id": "grok-4"}, {"id": "grok-4-fast-reasoning"}, {"id": "grok-4-fast-non-reasoning"}, {"id": "grok-code-fast-1"}, {"id": "grok-2-image-1212"}, {"id": "grok-2-vision-1212"}]}


def test_xai_model_discovery_picks_strongest_grok(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "xai")
    prov.set_transport(transport({("GET", "/models"): (200, GROK_MODELS)}))
    registry.reset()
    assert registry.choose_model("xai", "reasoning") == "grok-4"
    assert registry.choose_model("xai", "fast") == "grok-3-mini"
    research = registry.choose_model("xai", "research")
    assert "fast" in research and "image" not in research and "code" not in research


def test_xai_explicit_model_overrides_discovery(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    monkeypatch.setattr(settings, "XAI_MODEL", "grok-4-custom")
    registry.reset()
    assert registry.choose_model("xai", "reasoning") == "grok-4-custom"
    assert registry.choose_model("xai", "fast") == "grok-4-custom"


def test_xai_generate_request_and_response_format(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    t = transport({("POST", "/chat/completions"): (200, {"choices": [{"message": {"content": "Intramuscular adrenaline."}}], "usage": {"total_tokens": 9}})})
    prov.set_transport(t)
    res = prov.PROVIDERS["xai"].generate("grok-4", [ChatMessage("user", "q")], system="sys", json_mode=True, max_tokens=100)
    assert res.text == "Intramuscular adrenaline." and res.provider == "xai" and res.model == "grok-4"
    req = t.calls[0]
    assert str(req.url) == "https://api.x.ai/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {XAI_KEY}"
    body = json.loads(req.content)
    assert body["model"] == "grok-4" and body["messages"][0] == {"role": "system", "content": "sys"} and body["response_format"] == {"type": "json_object"}


def test_xai_stream_parses_sse(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    sse = "".join(f"data: {json.dumps({'choices': [{'delta': {'content': w}}]})}\n\n" for w in ["Adren", "aline", " IM"]) + "data: [DONE]\n\n"
    prov.set_transport(transport({("POST", "/chat/completions"): (200, sse)}))
    assert "".join(prov.PROVIDERS["xai"].stream("grok-4", [ChatMessage("user", "q")])) == "Adrenaline IM"


def test_xai_has_no_embeddings(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    with pytest.raises(ProviderError):
        prov.PROVIDERS["xai"].embed("x", ["a"])


def test_unconfigured_xai_is_skipped_and_ollama_never_primary(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", "")
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "xai,groq,gemini,anthropic,openai")
    registry.reset()
    assert registry.candidates("reasoning") == []


# ----------------------------------------------------------------------------- Groq


GROQ_MODELS = {"data": [
    {"id": "openai/gpt-oss-120b", "context_window": 131072, "active": True}, {"id": "openai/gpt-oss-20b", "context_window": 131072, "active": True},
    {"id": "qwen/qwen3.8-27b", "context_window": 131072, "active": True}, {"id": "whisper-large-v3", "context_window": 448, "active": True},
    {"id": "meta-llama/llama-prompt-guard-2-86m", "context_window": 512, "active": True}, {"id": "canopylabs/orpheus-v1-english", "context_window": 4000, "active": True},
    {"id": "allam-2-7b", "context_window": 4096, "active": True}, {"id": "openai/gpt-oss-safeguard-20b", "context_window": 131072, "active": True},
]}


def test_groq_model_selection_excludes_audio_and_guard_models(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    prov.set_transport(transport({("GET", "/models"): (200, GROQ_MODELS)}))
    registry.reset()
    assert registry.choose_model("groq", "reasoning") == "openai/gpt-oss-120b"
    assert registry.choose_model("groq", "research") == "qwen/qwen3.8-27b"
    assert registry.choose_model("groq", "fast") == "openai/gpt-oss-20b"


def test_groq_gpt_oss_gets_reasoning_headroom(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    t = transport({("POST", "/chat/completions"): (200, {"choices": [{"message": {"content": "ok"}}]})})
    prov.set_transport(t)
    prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "q")], max_tokens=200)
    body = json.loads(t.calls[0].content)
    assert body["reasoning_effort"] == "medium" and body["max_completion_tokens"] >= 1500


def test_reasoning_tags_are_stripped(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    prov.set_transport(transport({("POST", "/chat/completions"): (200, {"choices": [{"message": {"content": "<think>hidden chain of thought</think>Final answer."}}]})}))
    assert prov.PROVIDERS["groq"].generate("qwen/x", [ChatMessage("user", "q")]).text == "Final answer."


def test_think_filter_handles_split_tags():
    f = prov._ThinkFilter()
    out = "".join(f.feed(c) for c in ["Hel", "lo <thi", "nk>secret", " stuff</th", "ink> world"]) + f.flush()
    assert out.replace("  ", " ").strip() == "Hello world"


# ----------------------------------------------------------------------------- other providers (format only)


def test_openai_restricted_models_omit_temperature(monkeypatch):
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-testtesttesttesttest")
    t = transport({("POST", "/chat/completions"): (200, {"choices": [{"message": {"content": "ok"}}]})})
    prov.set_transport(t)
    prov.PROVIDERS["openai"].generate("gpt-5", [ChatMessage("user", "q")])
    assert "temperature" not in json.loads(t.calls[0].content)


def test_gemini_generate_stream_and_embed(monkeypatch):
    monkeypatch.setattr(settings, "GEMINI_API_KEY", "AIzaTESTTESTTESTTESTTEST12345")
    gen = {"candidates": [{"content": {"parts": [{"text": "hidden", "thought": True}, {"text": "Visible."}]}}]}
    sse = f"data: {json.dumps(gen)}\n\n"
    t = transport({("POST", ":generateContent"): (200, gen), ("POST", ":streamGenerateContent"): (200, sse), ("POST", ":batchEmbedContents"): (200, {"embeddings": [{"values": [0.1, 0.2]}]})})
    prov.set_transport(t)
    p = prov.PROVIDERS["gemini"]
    assert p.generate("gemini-x", [ChatMessage("user", "hi")], system="s").text == "Visible."
    assert "".join(p.stream("gemini-x", [ChatMessage("user", "hi")])) == "Visible."
    assert p.embed("emb", ["t"]) == [[0.1, 0.2]]
    assert "x-goog-api-key" in t.calls[0].headers and "key=" not in str(t.calls[0].url)  # key travels in a header, never in the URL


def test_anthropic_generate(monkeypatch):
    monkeypatch.setattr(settings, "ANTHROPIC_API_KEY", "sk-ant-TESTTESTTESTTEST")
    t = transport({("POST", "/v1/messages"): (200, {"content": [{"type": "text", "text": "Hello"}]})})
    prov.set_transport(t)
    assert prov.PROVIDERS["anthropic"].generate("claude-x", [ChatMessage("user", "hi")], system="s").text == "Hello"
    assert t.calls[0].headers["anthropic-version"]


def test_ollama_embed_and_tags():
    t = transport({("POST", "/api/embed"): (200, {"embeddings": [[1.0, 0.0]]}), ("GET", "/api/tags"): (200, {"models": [{"name": "nomic-embed-text:latest", "size": 5}]})})
    prov.set_transport(t)
    assert prov.PROVIDERS["ollama"].embed("nomic-embed-text", ["x"]) == [[1.0, 0.0]]
    assert prov.PROVIDERS["ollama"].list_models()[0]["id"] == "nomic-embed-text:latest"


# ----------------------------------------------------------------------------- routing, fallback, resilience


def test_router_falls_back_when_primary_fails_with_rate_limit(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "OPENAI_API_KEY", "sk-testtesttesttesttest")
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq,openai")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setattr(settings, "OPENAI_REASONING_MODEL", "gpt-x")

    def handler(request: httpx.Request) -> httpx.Response:
        if "groq.com" in str(request.url):
            return httpx.Response(429, json={"error": {"message": "rate limit"}}, headers={"retry-after": "120"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "from openai"}}]})

    prov.set_transport(httpx.MockTransport(handler))
    registry.reset()
    res = llm.complete("reasoning", [ChatMessage("user", "q")])
    assert res.provider == "openai" and res.text == "from openai"
    assert registry.tripped("groq", "openai/gpt-oss-120b")  # 429 opens the circuit for that model only


def test_rate_limited_model_falls_back_to_a_sibling_model_of_the_same_provider(monkeypatch):
    """A per-model rate limit (e.g. Groq's tokens-per-minute cap on one model) must not push us off the provider."""
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq")
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        model = json.loads(request.content)["model"]
        seen.append(model)
        if model == "qwen/qwen3.8-27b":
            return httpx.Response(429, json={"error": {"message": "Rate limit reached ... Please try again in 13.08s."}})
        return httpx.Response(200, json={"choices": [{"message": {"content": f"answered by {model}"}}]})

    prov.set_transport(httpx.MockTransport(handler))
    registry.reset()
    res = llm.complete("research", [ChatMessage("user", "q")])
    assert seen[0] == "qwen/qwen3.8-27b" and res.provider == "groq" and res.model != "qwen/qwen3.8-27b"
    assert registry.tripped("groq", "qwen/qwen3.8-27b") and not registry.tripped("groq")
    assert registry.choose_model("groq", "research") != "qwen/qwen3.8-27b"  # skipped while rate-limited
    assert registry.candidates("research")  # provider is still usable
    err = ProviderError("groq", "HTTP 429: Please try again in 13.08s.", 429)
    assert err.retry_after == pytest.approx(13.08)


def test_router_raises_ai_unavailable_when_everything_fails(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq")
    monkeypatch.setattr(settings, "GROQ_MODEL", "openai/gpt-oss-120b")
    prov.set_transport(transport({("POST", "/chat/completions"): (500, {"error": {"message": "boom"}})}))
    registry.reset()
    with pytest.raises(AIUnavailable):
        llm.complete("reasoning", [ChatMessage("user", "q")])


def test_network_error_is_translated_not_raised(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq")
    monkeypatch.setattr(settings, "GROQ_MODEL", "m")

    def handler(request):
        raise httpx.ConnectError("no route to host")

    prov.set_transport(httpx.MockTransport(handler))
    registry.reset()
    with pytest.raises(AIUnavailable):
        llm.complete("fast", [ChatMessage("user", "q")])


def test_stream_falls_back_before_first_token(monkeypatch, fake_llm):
    fake_llm.fail = False
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "GROQ_MODEL", "m")
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq,ollama")
    prov.set_transport(transport({("POST", "/chat/completions"): (503, {"error": {"message": "down"}})}))
    registry.reset()
    handle = llm.stream("reasoning", [ChatMessage("user", "hello")], system="plain")
    assert handle.provider == "ollama"


def test_select_role_routing_is_cost_aware():
    assert llm.select_role("What is a stroke?") == "fast"
    assert llm.select_role("Explain the pathophysiology and management of heart failure") == "reasoning"
    assert llm.select_role("A 64-year-old man with inferior STEMI is hypotensive. Next step?") == "reasoning"
    assert llm.select_role("Explain the pathophysiology and management of heart failure", plan="FREE") == "research"  # FREE never gets the strongest tier
    assert llm.select_role("anything", force_hard=True) == "reasoning"


def test_parse_json_loose():
    assert llm.parse_json_loose('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json_loose('Sure! Here it is: {"a": [1,2]} thanks') == {"a": [1, 2]}
    assert llm.parse_json_loose("not json") is None


# ----------------------------------------------------------------------------- secrets never leak


def test_redact_removes_configured_and_pattern_keys(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    text = f"error calling with {GROQ_KEY} and Bearer {XAI_KEY} and header xai-ANOTHERKEY0123456789abcdef and gsk_UNKNOWNKEY0123456789abcd"
    out = redact(text)
    for secret in (GROQ_KEY, XAI_KEY, "ANOTHERKEY", "UNKNOWNKEY"):
        assert secret not in out


def test_provider_error_message_never_contains_key(monkeypatch):
    monkeypatch.setattr(settings, "XAI_API_KEY", XAI_KEY)
    prov.set_transport(transport({("POST", "/chat/completions"): (401, {"error": {"message": f"Invalid API key {XAI_KEY}"}})}))
    with pytest.raises(ProviderError) as e:
        prov.PROVIDERS["xai"].generate("grok-4", [ChatMessage("user", "q")])
    assert XAI_KEY not in str(e.value) and e.value.status == 401


def test_ai_status_endpoint_does_not_expose_keys(client, student, monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    body = client.get("/api/ai/status", headers=student["headers"]).text
    assert GROQ_KEY not in body and "gsk_" not in body


def test_admin_ai_health_does_not_expose_keys(client, admin, monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    prov.set_transport(transport({("GET", "/models"): (401, {"error": {"message": f"bad key {GROQ_KEY}"}})}))
    registry.reset()
    assert GROQ_KEY not in client.get("/api/admin/ai/health?refresh=true", headers=admin["headers"]).text


def test_a_dropped_connection_is_retried_once_before_the_provider_is_given_up(monkeypatch):
    """One TLS 'unexpected EOF' used to take the whole provider out of rotation for a minute: every learner got a source summary meanwhile."""
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF occurred in violation of protocol")
        return httpx.Response(200, json={"choices": [{"message": {"content": "answered after one retry"}}]})

    prov.set_transport(httpx.MockTransport(handler))
    registry.reset()
    res = llm.complete("reasoning", [ChatMessage("user", "q")])
    assert res.text == "answered after one retry" and calls["n"] == 2 and not registry.tripped("groq")


def test_a_timeout_is_not_retried(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq")
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        calls["n"] += 1
        raise httpx.ReadTimeout("slow")

    prov.set_transport(httpx.MockTransport(handler))
    registry.reset()
    with pytest.raises(AIUnavailable):
        llm.complete("reasoning", [ChatMessage("user", "q")], allow_downgrade=False)
    assert calls["n"] == 1 and registry.tripped("groq")


def test_a_localhost_ollama_is_not_a_provider_in_production(monkeypatch):
    ollama = prov.PROVIDERS["ollama"]
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setattr(settings, "ENVIRONMENT", "development")
    assert ollama.configured()
    monkeypatch.setattr(settings, "ENVIRONMENT", "production")
    assert not ollama.configured()
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://ollama:11434")  # a sidecar container is a real configuration
    assert ollama.configured()


def test_an_answer_cut_off_by_the_output_limit_is_reported_not_passed_off_as_complete(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "GROQ_TPM_LIMIT", 0)
    sse = 'data: {"choices":[{"delta":{"content":"Step 1: potassium"},"finish_reason":null}]}\n\ndata: {"choices":[{"delta":{},"finish_reason":"length"}]}\n\ndata: [DONE]\n\n'
    prov.set_transport(transport({("POST", "/chat/completions"): (200, sse, {"content-type": "text/event-stream"})}))
    pieces = list(prov.PROVIDERS["groq"].stream("openai/gpt-oss-120b", [ChatMessage("user", "q")]))
    assert pieces[0] == "Step 1: potassium" and pieces[-1] == prov.CUT_MARK
    prov.set_transport(transport({("POST", "/chat/completions"): (200, {"choices": [{"message": {"content": "partial"}, "finish_reason": "length"}]})}))
    res = prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "q")])
    assert res.truncated and res.text == "partial"
    prov.set_transport(transport({("POST", "/chat/completions"): (200, {"choices": [{"message": {"content": "done"}, "finish_reason": "stop"}]})}))
    assert not prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "q")]).truncated
