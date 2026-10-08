"""Groq's free tier allows ~8000 tokens per minute per model, counting the requested answer size: the provider must stay inside it
instead of firing requests that come back as 429 and cascade through every model."""

from __future__ import annotations

import json

import httpx
import pytest

from app.ai import providers as prov
from app.ai import router as llm
from app.ai.providers import ChatMessage, ProviderError, estimate_tokens
from app.ai.router import AIUnavailable, registry
from app.core.config import settings

from .test_ai_providers import GROQ_KEY, GROQ_MODELS


@pytest.fixture(autouse=True)
def _budget(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_API_KEY", GROQ_KEY)
    monkeypatch.setattr(settings, "GROQ_TPM_LIMIT", 8000)
    monkeypatch.setattr(settings, "AI_FALLBACK_ORDER", "groq")
    monkeypatch.setattr(llm, "BUDGET_WAIT_SECONDS", 0.0)  # tests that exercise the waiting set it themselves
    prov.token_window.clear()
    registry.reset()
    yield
    prov.set_transport(None)
    prov.token_window.clear()
    registry.reset()


def _server(seen: list, usage_total: int | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        body = json.loads(request.content)
        seen.append(body)
        out = {"choices": [{"message": {"content": "ok"}}]}
        if usage_total is not None:
            out["usage"] = {"total_tokens": usage_total}
        return httpx.Response(200, json=out)

    prov.set_transport(httpx.MockTransport(handler))


def test_estimate_is_pessimistic_for_cyrillic_and_arabic():
    assert estimate_tokens("hello world " * 10) < estimate_tokens("привет мир " * 10) * 1.5
    assert estimate_tokens("а" * 300) >= 100 and estimate_tokens("ا" * 300) >= 100


def test_the_answer_size_is_cut_to_fit_the_minute():
    seen: list = []
    _server(seen)
    big_prompt = "x" * 18000  # ~5300 tokens
    prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", big_prompt)], max_tokens=3000)
    body = seen[0]
    assert 300 <= body["max_completion_tokens"] <= 8000 * 0.94 - 5000
    prov.token_window.clear()
    seen.clear()
    prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "short")], max_tokens=3000)
    assert seen[0]["max_completion_tokens"] == 4500  # a small prompt keeps the full answer plus the reasoning headroom


def test_a_prompt_that_fills_the_minute_is_refused_without_a_request_and_without_tripping_the_model():
    seen: list = []
    _server(seen)
    with pytest.raises(ProviderError) as e:
        prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "x" * 30000)])
    assert e.value.status == 413 and not seen
    llm._handle_failure(llm.ModelChoice("groq", "openai/gpt-oss-120b", "reasoning"), e.value)
    assert not registry.tripped("groq") and not registry.tripped("groq", "openai/gpt-oss-120b")


def test_a_model_whose_minute_is_spent_is_skipped_locally_and_a_sibling_answers():
    seen: list = []
    _server(seen)
    msg = [ChatMessage("user", "x" * 9000)]  # ~2700 tokens, plus ~4500 answer
    first = llm.complete("reasoning", msg, max_tokens=3000)
    second = llm.complete("reasoning", msg, max_tokens=3000)
    assert first.model == "openai/gpt-oss-120b"
    assert second.model != "openai/gpt-oss-120b"  # the first model had no minute left; no request was wasted on it
    assert [b["model"] for b in seen].count("openai/gpt-oss-120b") == 1
    assert not registry.tripped("groq", "openai/gpt-oss-120b") and not registry.tripped("groq")  # a spent budget is not a broken model


def test_the_estimate_is_replaced_by_the_real_usage():
    seen: list = []
    _server(seen, usage_total=400)
    for _ in range(5):  # estimates alone (~4500 each) would have refused the second call
        prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "hello")], max_tokens=3000)
    assert len(seen) == 5 and prov.token_window.used("groq:openai/gpt-oss-120b") == 2000


def test_the_budget_can_be_switched_off_for_a_paid_tier(monkeypatch):
    monkeypatch.setattr(settings, "GROQ_TPM_LIMIT", 0)
    seen: list = []
    _server(seen)
    prov.PROVIDERS["groq"].generate("openai/gpt-oss-120b", [ChatMessage("user", "x" * 30000)], max_tokens=3000)
    assert seen[0]["max_completion_tokens"] == 4500


def test_the_window_forgets_after_a_minute(monkeypatch):
    w = prov._TokenWindow()
    ev, _ = w.reserve("k", 7000, 8000)
    assert ev is not None
    none, wait = w.reserve("k", 3000, 8000)
    assert none is None and 1 <= wait <= 61
    ev[0] -= 61  # the first call is now older than a minute
    assert w.reserve("k", 3000, 8000)[0] is not None


def test_a_too_large_429_from_groq_does_not_trip_the_model():
    err = ProviderError("groq", "HTTP 429: Request too large for model `openai/gpt-oss-120b` ... tokens per minute (TPM): Limit 8000, Requested 9500", 429)
    llm._handle_failure(llm.ModelChoice("groq", "openai/gpt-oss-120b", "reasoning"), err)
    assert not registry.tripped("groq", "openai/gpt-oss-120b")


def test_stream_over_budget_falls_back_instead_of_raising():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        sse = 'data: {"choices":[{"delta":{"content":"hi"}}]}\n\ndata: [DONE]\n\n'
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    prov.set_transport(httpx.MockTransport(handler))
    prov.token_window.reserve("groq:openai/gpt-oss-120b", 7900, 8000)
    handle = llm.stream("reasoning", [ChatMessage("user", "hello")], max_tokens=500)
    assert handle.model != "openai/gpt-oss-120b" and "".join(handle).startswith("hi")


def test_everything_spent_ends_in_ai_unavailable_not_a_crash():
    _server([])
    for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        prov.token_window.reserve(f"groq:{m}", 7900, 8000)
    with pytest.raises(AIUnavailable):
        llm.complete("reasoning", [ChatMessage("user", "hello")])


def test_a_finished_stream_costs_what_it_produced_not_what_it_was_allowed():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        sse = 'data: {"choices":[{"delta":{"content":"short answer"}}]}\n\ndata: [DONE]\n\n'
        return httpx.Response(200, text=sse, headers={"content-type": "text/event-stream"})

    prov.set_transport(httpx.MockTransport(handler))
    for _ in range(4):  # the allowance alone (~3500 tokens each) would have refused the third
        handle = llm.stream("reasoning", [ChatMessage("user", "hello")], max_tokens=2048)
        assert "".join(handle) == "short answer" and handle.model == "openai/gpt-oss-120b"
    assert prov.token_window.used("groq:openai/gpt-oss-120b") < 2000


def test_a_call_waits_for_the_budget_to_free_up_instead_of_giving_up(monkeypatch):
    import threading
    import time

    monkeypatch.setattr(llm, "BUDGET_WAIT_SECONDS", 5.0)
    monkeypatch.setattr(llm, "BUDGET_RETRY_EVERY", 0.05)
    seen: list = []
    _server(seen)
    events = [prov.token_window.reserve(f"groq:{m}", 7900, 8000)[0] for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b")]

    def finish_a_call():  # a running call ends and its reservation shrinks to what it really used
        time.sleep(0.3)
        events[0][1] = 300.0

    threading.Thread(target=finish_a_call).start()
    t0 = time.monotonic()
    res = llm.complete("reasoning", [ChatMessage("user", "hello")])
    assert res.text == "ok" and 0.2 < time.monotonic() - t0 < 4


def test_waiting_for_the_budget_has_a_limit(monkeypatch):
    import time

    monkeypatch.setattr(llm, "BUDGET_WAIT_SECONDS", 0.4)
    monkeypatch.setattr(llm, "BUDGET_RETRY_EVERY", 0.1)
    _server([])
    for m in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
        prov.token_window.reserve(f"groq:{m}", 7900, 8000)
    t0 = time.monotonic()
    with pytest.raises(AIUnavailable):
        llm.complete("reasoning", [ChatMessage("user", "hello")])
    assert time.monotonic() - t0 < 3


def test_a_real_provider_error_is_not_waited_out(monkeypatch):
    import time

    monkeypatch.setattr(llm, "BUDGET_WAIT_SECONDS", 5.0)
    monkeypatch.setattr(llm, "BUDGET_RETRY_EVERY", 0.5)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json=GROQ_MODELS)
        return httpx.Response(500, json={"error": {"message": "boom"}})

    prov.set_transport(httpx.MockTransport(handler))
    t0 = time.monotonic()
    with pytest.raises(AIUnavailable):
        llm.complete("reasoning", [ChatMessage("user", "hello")])
    assert time.monotonic() - t0 < 2
