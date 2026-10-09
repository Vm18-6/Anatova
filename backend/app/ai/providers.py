"""Provider abstraction: one interface over xAI Grok, Gemini, OpenAI, Anthropic and Ollama (plain HTTP via httpx)."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from urllib.parse import urlparse
from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field

import httpx

from app.core.config import settings

logger = logging.getLogger("anatova.ai")

# Tests can install an httpx transport (e.g. httpx.MockTransport) here.
_TRANSPORT: httpx.BaseTransport | None = None


def set_transport(transport: httpx.BaseTransport | None) -> None:
    global _TRANSPORT
    _TRANSPORT = transport


def http_client(timeout: float | None = None) -> httpx.Client:
    return httpx.Client(
        timeout=timeout or settings.LLM_TIMEOUT_SECONDS,
        transport=_TRANSPORT,
        follow_redirects=False,
    )


def redact(text: str) -> str:
    """Remove any configured API key from text that may end up in logs, exceptions or API responses."""
    for secret in (
        settings.XAI_API_KEY, settings.GROQ_API_KEY, settings.GEMINI_API_KEY, settings.OPENAI_API_KEY, settings.ANTHROPIC_API_KEY, settings.TAVILY_API_KEY, settings.BRAVE_API_KEY, settings.NCBI_API_KEY,
    ):
        if secret and len(secret) >= 8:
            text = text.replace(secret, "***")
    text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9_\-\.]{12,}", r"\1***", text)
    return re.sub(r"\b(xai|gsk|sk|AIza)[-_A-Za-z0-9]{16,}", "***", text)


class RedactingFilter(logging.Filter):
    """Attached to the root logger so no third-party log line (httpx, uvicorn, ...) can leak a credential."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(record.getMessage())
            record.args = ()
        except Exception:  # noqa: BLE001
            pass
        return True


class ProviderError(Exception):
    def __init__(self, provider: str, message: str, status: int | None = None, retry_after: float | None = None):
        super().__init__(redact(f"[{provider}] {message}"))
        self.provider = provider
        self.status = status
        if retry_after is None:  # providers often say "Please try again in 13.08s" in the message
            m = re.search(r"try again in (\d+(?:\.\d+)?)\s*(ms|s|m)\b", message)
            if m:
                retry_after = float(m.group(1)) * {"ms": 0.001, "s": 1, "m": 60}[m.group(2)]
        self.retry_after = retry_after


class ProviderUnavailable(ProviderError):
    """Provider is not configured or cannot be reached."""


def _unavailable(provider: str, exc: Exception) -> ProviderUnavailable:
    """The provider could not be reached. A dropped or reset connection (the TLS 'unexpected EOF' a free host throws now and then) is marked
    `transient`: the router asks once more before it takes the provider out of rotation. A timeout is not retried (it would double the wait)."""
    err = ProviderUnavailable(provider, str(exc))
    err.transient = isinstance(exc, httpx.TransportError) and not isinstance(exc, httpx.TimeoutException)  # type: ignore[attr-defined]
    return err


class BudgetExceeded(ProviderError):
    """The model's per-minute token budget is spent (decided locally, no request was sent). It frees up as running calls finish."""


@dataclass
class ChatMessage:
    role: str  # user | assistant
    content: str


@dataclass
class LLMResult:
    text: str
    provider: str
    model: str
    latency_ms: int = 0
    usage: dict = field(default_factory=dict)
    truncated: bool = False  # the model stopped because it reached the output limit, not because it had finished


class Provider(ABC):
    name: str = "base"
    supports_embeddings: bool = False

    @abstractmethod
    def configured(self) -> bool: ...

    @abstractmethod
    def list_models(self) -> list[dict]:
        """Return raw model descriptors: {"id": str, "methods": [..], "created": int|None, "size": int|None}."""

    @abstractmethod
    def generate(
        self,
        model: str,
        messages: list[ChatMessage],
        *,
        system: str = "",
        temperature: float = 0.3,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> LLMResult: ...

    @abstractmethod
    def stream(
        self,
        model: str,
        messages: list[ChatMessage],
        *,
        system: str = "",
        temperature: float = 0.3,
        max_tokens: int | None = None,
    ) -> Iterator[str]: ...

    def embed(self, model: str, texts: list[str], *, task: str = "document") -> list[list[float]]:
        raise ProviderError(self.name, "embeddings not supported")

    def _raise_for(self, resp: httpx.Response) -> None:
        if resp.status_code >= 400:
            try:
                detail = resp.json()
                detail = detail.get("error", detail) if isinstance(detail, dict) else detail
                msg = detail.get("message") if isinstance(detail, dict) else str(detail)
            except Exception:  # noqa: BLE001
                msg = resp.text[:300]
            raise ProviderError(self.name, f"HTTP {resp.status_code}: {str(msg)[:300]}", resp.status_code, _retry_after(resp))


CUT_MARK = "\u2063[length-limit]\u2063"  # a stream ends with this when the model was cut off by the output limit; the router's caller removes it and says so


_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.S)


def _strip_think(text: str) -> str:
    """Drop chain-of-thought blocks that some open-weight reasoning models inline into `content`."""
    text = _THINK_RE.sub("", text)
    return re.sub(r"^.*?</think>\s*", "", text, flags=re.S) if "</think>" in text else text


class _ThinkFilter:
    """Streaming version of _strip_think (tags may be split across chunks)."""

    def __init__(self) -> None:
        self.buf, self.inside, self.seen = "", False, False

    def feed(self, chunk: str) -> str:
        self.buf += chunk
        out = ""
        while True:
            if self.inside:
                i = self.buf.find("</think>")
                if i == -1:
                    self.buf = self.buf[-8:]  # keep a possible partial closing tag
                    return out
                self.buf, self.inside = self.buf[i + 8 :].lstrip(), False
            else:
                i = self.buf.find("<think>")
                if i == -1:
                    keep = 6 if "<" in self.buf[-6:] else 0  # hold back a possible partial opening tag
                    out += self.buf[: len(self.buf) - keep]
                    self.buf = self.buf[len(self.buf) - keep :]
                    return out
                out += self.buf[:i]
                self.buf, self.inside = self.buf[i + 7 :], True

    def flush(self) -> str:
        out = "" if self.inside else self.buf
        self.buf = ""
        return out


def _retry_after(resp: httpx.Response) -> float | None:
    try:
        return float(resp.headers.get("retry-after", ""))
    except ValueError:
        return None


def _sse_data_lines(resp: httpx.Response) -> Iterator[str]:
    for line in resp.iter_lines():
        if line.startswith("data:"):
            payload = line[5:].strip()
            if payload and payload != "[DONE]":
                yield payload


# --------------------------------------------------------------------- Gemini


class GeminiProvider(Provider):
    name = "gemini"
    supports_embeddings = True

    def configured(self) -> bool:
        return bool(settings.GEMINI_API_KEY)

    def _headers(self) -> dict:
        return {"x-goog-api-key": settings.GEMINI_API_KEY, "Content-Type": "application/json"}

    def list_models(self) -> list[dict]:
        if not self.configured():
            raise ProviderUnavailable(self.name, "GEMINI_API_KEY not set")
        out: list[dict] = []
        token = None
        with http_client(30) as c:
            for _ in range(10):
                params = {"pageSize": 200}
                if token:
                    params["pageToken"] = token
                try:
                    r = c.get(f"{settings.GEMINI_BASE_URL}/models", headers=self._headers(), params=params)
                except httpx.HTTPError as e:
                    raise _unavailable(self.name, e) from e
                self._raise_for(r)
                data = r.json()
                for m in data.get("models", []):
                    out.append(
                        {
                            "id": m["name"].split("/", 1)[-1],
                            "methods": m.get("supportedGenerationMethods", []),
                            "created": None,
                            "input_limit": m.get("inputTokenLimit"),
                            "output_limit": m.get("outputTokenLimit"),
                            "version": m.get("version", ""),
                        }
                    )
                token = data.get("nextPageToken")
                if not token:
                    break
        return out

    def _body(self, messages, system, temperature, max_tokens, json_mode) -> dict:
        contents = [
            {"role": "user" if m.role == "user" else "model", "parts": [{"text": m.content}]} for m in messages
        ]
        gen: dict = {"temperature": temperature, "maxOutputTokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS}
        if json_mode:
            gen["responseMimeType"] = "application/json"
        body: dict = {"contents": contents, "generationConfig": gen}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    @staticmethod
    def _text_of(data: dict) -> str:
        cands = data.get("candidates") or []
        if not cands:
            fb = data.get("promptFeedback", {})
            raise ProviderError("gemini", f"empty response ({fb.get('blockReason', 'no candidates')})")
        parts = (cands[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))

    def generate(self, model, messages, *, system="", temperature=0.3, max_tokens=None, json_mode=False) -> LLMResult:
        if not self.configured():
            raise ProviderUnavailable(self.name, "GEMINI_API_KEY not set")
        t0 = time.monotonic()
        try:
            with http_client() as c:
                r = c.post(
                    f"{settings.GEMINI_BASE_URL}/models/{model}:generateContent",
                    headers=self._headers(),
                    json=self._body(messages, system, temperature, max_tokens, json_mode),
                )
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e
        self._raise_for(r)
        data = r.json()
        return LLMResult(
            self._text_of(data), self.name, model, int((time.monotonic() - t0) * 1000), data.get("usageMetadata", {})
        )

    def stream(self, model, messages, *, system="", temperature=0.3, max_tokens=None) -> Iterator[str]:
        if not self.configured():
            raise ProviderUnavailable(self.name, "GEMINI_API_KEY not set")
        try:
            with http_client() as c, c.stream(
                "POST",
                f"{settings.GEMINI_BASE_URL}/models/{model}:streamGenerateContent",
                params={"alt": "sse"},
                headers=self._headers(),
                json=self._body(messages, system, temperature, max_tokens, False),
            ) as r:
                if r.status_code >= 400:
                    r.read()
                    self._raise_for(r)
                for payload in _sse_data_lines(r):
                    try:
                        chunk = self._text_of(json.loads(payload))
                    except ProviderError:
                        continue
                    if chunk:
                        yield chunk
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e

    def embed(self, model, texts, *, task="document") -> list[list[float]]:
        if not self.configured():
            raise ProviderUnavailable(self.name, "GEMINI_API_KEY not set")
        task_type = "RETRIEVAL_QUERY" if task == "query" else "RETRIEVAL_DOCUMENT"
        out: list[list[float]] = []
        with http_client(60) as c:
            for i in range(0, len(texts), 50):
                batch = texts[i : i + 50]
                body = {
                    "requests": [
                        {"model": f"models/{model}", "content": {"parts": [{"text": t[:8000]}]}, "taskType": task_type}
                        for t in batch
                    ]
                }
                try:
                    r = c.post(f"{settings.GEMINI_BASE_URL}/models/{model}:batchEmbedContents", headers=self._headers(), json=body)
                except httpx.HTTPError as e:
                    raise _unavailable(self.name, e) from e
                self._raise_for(r)
                out.extend(e["values"] for e in r.json()["embeddings"])
        return out


# --------------------------------------------------------------------- OpenAI


class OpenAIProvider(Provider):
    name = "openai"
    supports_embeddings = True

    _env = "OPENAI"

    @property
    def _key(self) -> str:
        return getattr(settings, f"{self._env}_API_KEY")

    @property
    def _base(self) -> str:
        return getattr(settings, f"{self._env}_BASE_URL")

    def configured(self) -> bool:
        return bool(self._key)

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}

    def list_models(self) -> list[dict]:
        if not self.configured():
            raise ProviderUnavailable(self.name, f"{self._env}_API_KEY not set")
        try:
            with http_client(30) as c:
                r = c.get(f"{self._base}/models", headers=self._headers())
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e
        self._raise_for(r)
        return [{"id": m["id"], "methods": [], "created": m.get("created"), "context": m.get("context_window"), "active": m.get("active", True)} for m in r.json().get("data", [])]

    def _restricted(self, model: str) -> bool:
        m = model.lower()
        return m.startswith(("o1", "o3", "o4", "gpt-5"))

    def _body(self, model, messages, system, temperature, max_tokens, json_mode, stream=False) -> dict:
        msgs = ([{"role": "system", "content": system}] if system else []) + [
            {"role": m.role, "content": m.content} for m in messages
        ]
        body: dict = {"model": model, "messages": msgs, "max_completion_tokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS}
        if not self._restricted(model):
            body["temperature"] = temperature
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if stream:
            body["stream"] = True
        return body

    def generate(self, model, messages, *, system="", temperature=0.3, max_tokens=None, json_mode=False) -> LLMResult:
        if not self.configured():
            raise ProviderUnavailable(self.name, f"{self._env}_API_KEY not set")
        t0 = time.monotonic()
        body = self._body(model, messages, system, temperature, max_tokens, json_mode)
        try:
            with http_client() as c:
                r = c.post(f"{self._base}/chat/completions", headers=self._headers(), json=body)
                if r.status_code == 400 and "temperature" in r.text and "temperature" in body:
                    body.pop("temperature")
                    r = c.post(f"{self._base}/chat/completions", headers=self._headers(), json=body)
                if r.status_code == 400 and "reasoning_effort" in body and "reasoning_effort" in r.text:
                    body.pop("reasoning_effort")
                    r = c.post(f"{self._base}/chat/completions", headers=self._headers(), json=body)
                if r.status_code == 400 and json_mode and "response_format" in body and "response_format" in r.text:
                    body.pop("response_format")  # model without JSON mode: rely on the prompt + tolerant parser
                    r = c.post(f"{self._base}/chat/completions", headers=self._headers(), json=body)
                if r.status_code == 429:  # brief rate limit: honour a short Retry-After once, otherwise let the router fall back
                    wait = _retry_after(r)
                    if wait is not None and wait <= 8:
                        time.sleep(wait)
                        r = c.post(f"{self._base}/chat/completions", headers=self._headers(), json=body)
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e
        self._raise_for(r)
        data = r.json()
        text = _strip_think((data["choices"][0]["message"].get("content") or "") if data.get("choices") else "")
        cut = bool(data.get("choices")) and data["choices"][0].get("finish_reason") == "length"
        return LLMResult(text, self.name, model, int((time.monotonic() - t0) * 1000), data.get("usage", {}), truncated=cut)

    def stream(self, model, messages, *, system="", temperature=0.3, max_tokens=None) -> Iterator[str]:
        if not self.configured():
            raise ProviderUnavailable(self.name, f"{self._env}_API_KEY not set")
        body = self._body(model, messages, system, temperature, max_tokens, False, stream=True)
        try:
            with http_client() as c, c.stream(
                "POST", f"{self._base}/chat/completions", headers=self._headers(), json=body
            ) as r:
                if r.status_code >= 400:
                    r.read()
                    self._raise_for(r)
                think = _ThinkFilter()
                cut = False
                for payload in _sse_data_lines(r):
                    try:
                        choice = json.loads(payload)["choices"][0]
                        delta = choice["delta"].get("content")
                        cut = cut or choice.get("finish_reason") == "length"
                    except (KeyError, IndexError, json.JSONDecodeError):
                        continue
                    if delta:
                        out = think.feed(delta)
                        if out:
                            yield out
                tail = think.flush()
                if tail:
                    yield tail
                if cut:
                    yield CUT_MARK
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e

    def embed(self, model, texts, *, task="document") -> list[list[float]]:
        if not self.configured():
            raise ProviderUnavailable(self.name, f"{self._env}_API_KEY not set")
        out: list[list[float]] = []
        with http_client(60) as c:
            for i in range(0, len(texts), 96):
                try:
                    r = c.post(
                        f"{self._base}/embeddings",
                        headers=self._headers(),
                        json={"model": model, "input": [t[:8000] for t in texts[i : i + 96]]},
                    )
                except httpx.HTTPError as e:
                    raise _unavailable(self.name, e) from e
                self._raise_for(r)
                out.extend(d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"]))
        return out


# --------------------------------------------------------------------- xAI (Grok) — OpenAI-compatible API


class XAIProvider(OpenAIProvider):
    """xAI Grok. Same wire format as OpenAI chat completions; no embeddings endpoint is used (Ollama/Gemini handle embeddings)."""

    name = "xai"
    supports_embeddings = False
    _env = "XAI"

    def _restricted(self, model: str) -> bool:
        return False  # Grok accepts temperature and max_completion_tokens; unsupported params are retried without them

    def embed(self, model, texts, *, task="document"):  # noqa: ANN001
        raise ProviderError(self.name, "embeddings are not provided through xAI in ANATOVA")

# --------------------------------------------------------------------- Groq (GroqCloud, OpenAI-compatible; hosts open-weight models)


def estimate_tokens(text: str) -> int:
    """A slightly pessimistic token count, calibrated against Groq: ~3.9 characters per token in English, ~2.9 in German and Russian, ~2.5 in Arabic."""
    ascii_chars = sum(1 for c in text if ord(c) < 128)
    return int(ascii_chars / 3.0 + (len(text) - ascii_chars) / 2.2) + 4


class _TokenWindow:
    """Tokens spent on one model during the last 60 seconds. Groq's free tier allows about 8000 tokens per minute per model and counts the
    requested output size as well, so a call that cannot fit is better refused here (and sent to a sibling model) than answered with a 429."""

    def __init__(self) -> None:
        self._events: dict[str, list[list[float]]] = {}
        self._lock = threading.Lock()

    def _live(self, key: str, now: float) -> list[list[float]]:
        ev = [e for e in self._events.get(key, []) if now - e[0] < 60]
        self._events[key] = ev
        return ev

    def reserve(self, key: str, tokens: int, limit: int) -> tuple[list[float] | None, float]:
        """(event, 0) when the tokens fit into the window, (None, seconds_to_wait) when they do not."""
        now = time.monotonic()
        with self._lock:
            ev = self._live(key, now)
            used = sum(e[1] for e in ev)
            if used + tokens > limit:
                need, freed = used + tokens - limit, 0.0
                for e in ev:  # oldest first: the wait is until enough of them are older than a minute
                    freed += e[1]
                    if freed >= need:
                        return None, max(1.0, 60 - (now - e[0]) + 0.5)
                return None, 60.0
            event = [now, float(tokens)]
            ev.append(event)
            return event, 0.0

    def used(self, key: str) -> int:
        with self._lock:
            return int(sum(e[1] for e in self._live(key, time.monotonic())))

    def clear(self) -> None:
        with self._lock:
            self._events.clear()


token_window = _TokenWindow()


class GroqProvider(OpenAIProvider):
    name = "groq"
    supports_embeddings = False
    _env = "GROQ"

    def _restricted(self, model: str) -> bool:
        return False

    def _body(self, model, messages, system, temperature, max_tokens, json_mode, stream=False) -> dict:
        body = super()._body(model, messages, system, temperature, max_tokens, json_mode, stream)
        wanted = body["max_completion_tokens"]
        if "gpt-oss" in model.lower():
            # gpt-oss spends completion tokens on hidden reasoning first; without headroom `content` can come back empty.
            small = re.search(r"(?<!\d)20b", model.lower()) is not None  # not "120b"
            body["reasoning_effort"] = "low" if small else "medium"
            wanted += 600 if small else 1500
        limit = settings.GROQ_TPM_LIMIT
        if limit > 0:
            room = int(limit * 0.94) - self._prompt_cost(body)
            if room < 300:  # the question alone is (nearly) the whole minute: no answer would fit on this model
                raise ProviderError(self.name, f"request too large for the {limit}-token minute limit (~{limit * 0.94 - room:.0f} prompt tokens)", 413)
            wanted = min(wanted, room)
        body["max_completion_tokens"] = wanted
        return body

    @staticmethod
    def _prompt_cost(body: dict) -> int:
        return sum(estimate_tokens(m["content"]) + 4 for m in body["messages"])

    def _cost(self, model, messages, system, temperature, max_tokens, json_mode, stream=False) -> int:
        body = self._body(model, messages, system, temperature, max_tokens, json_mode, stream)
        return self._prompt_cost(body) + body["max_completion_tokens"]

    def generate(self, model, messages, *, system="", temperature=0.3, max_tokens=None, json_mode=False) -> LLMResult:
        if not self.configured():
            raise ProviderUnavailable(self.name, f"{self._env}_API_KEY not set")
        cost = self._cost(model, messages, system, temperature, max_tokens, json_mode)
        event = None
        if settings.GROQ_TPM_LIMIT > 0:
            event, wait = token_window.reserve(f"groq:{model}", cost, settings.GROQ_TPM_LIMIT)
            if event is None:
                raise BudgetExceeded(self.name, f"local token budget for {model} is used up; try again in {wait:.0f}s", 429, wait)
        res = super().generate(model, messages, system=system, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode)
        used = res.usage.get("total_tokens") if isinstance(res.usage, dict) else None
        if event is not None and isinstance(used, int) and used > 0:
            event[1] = float(used)  # replace the estimate by what the call really cost
        return res

    def stream(self, model, messages, *, system="", temperature=0.3, max_tokens=None) -> Iterator[str]:
        if not self.configured():
            raise ProviderUnavailable(self.name, f"{self._env}_API_KEY not set")
        body = self._body(model, messages, system, temperature, max_tokens, False, True)
        prompt = self._prompt_cost(body)
        event = None
        if settings.GROQ_TPM_LIMIT > 0:
            event, wait = token_window.reserve(f"groq:{model}", prompt + body["max_completion_tokens"], settings.GROQ_TPM_LIMIT)
            if event is None:
                raise BudgetExceeded(self.name, f"local token budget for {model} is used up; try again in {wait:.0f}s", 429, wait)
        return self._settled(super().stream(model, messages, system=system, temperature=temperature, max_tokens=max_tokens), event, prompt, 400 if "gpt-oss" in model.lower() else 0)

    @staticmethod
    def _settled(inner: Iterator[str], event: list[float] | None, prompt: int, hidden: int) -> Iterator[str]:
        """Pass the text through, and when the stream ends replace the reservation (prompt + the whole answer allowance) by what was really produced."""
        parts: list[str] = []
        try:
            for piece in inner:
                parts.append(piece)
                yield piece
        finally:
            if event is not None:
                event[1] = float(prompt + estimate_tokens("".join(parts)) + hidden)

    def embed(self, model, texts, *, task="document"):  # noqa: ANN001
        raise ProviderError(self.name, "embeddings are not provided through Groq in ANATOVA")

# --------------------------------------------------------------------- Anthropic


class AnthropicProvider(Provider):
    name = "anthropic"

    def configured(self) -> bool:
        return bool(settings.ANTHROPIC_API_KEY)

    def _headers(self) -> dict:
        return {
            "x-api-key": settings.ANTHROPIC_API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    def list_models(self) -> list[dict]:
        if not self.configured():
            raise ProviderUnavailable(self.name, "ANTHROPIC_API_KEY not set")
        try:
            with http_client(30) as c:
                r = c.get(f"{settings.ANTHROPIC_BASE_URL}/v1/models", headers=self._headers(), params={"limit": 100})
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e
        self._raise_for(r)
        return [{"id": m["id"], "methods": [], "created": m.get("created_at")} for m in r.json().get("data", [])]

    def _body(self, model, messages, system, temperature, max_tokens, stream=False) -> dict:
        body: dict = {
            "model": model,
            "max_tokens": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
        }
        if system:
            body["system"] = system
        if stream:
            body["stream"] = True
        return body

    def generate(self, model, messages, *, system="", temperature=0.3, max_tokens=None, json_mode=False) -> LLMResult:
        if not self.configured():
            raise ProviderUnavailable(self.name, "ANTHROPIC_API_KEY not set")
        if json_mode:
            system = (system + "\n\nRespond with a single valid JSON object only, no prose.").strip()
        t0 = time.monotonic()
        body = self._body(model, messages, system, temperature, max_tokens)
        try:
            with http_client() as c:
                r = c.post(f"{settings.ANTHROPIC_BASE_URL}/v1/messages", headers=self._headers(), json=body)
                if r.status_code == 400 and "temperature" in r.text:
                    body.pop("temperature", None)
                    r = c.post(f"{settings.ANTHROPIC_BASE_URL}/v1/messages", headers=self._headers(), json=body)
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e
        self._raise_for(r)
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        return LLMResult(text, self.name, model, int((time.monotonic() - t0) * 1000), data.get("usage", {}))

    def stream(self, model, messages, *, system="", temperature=0.3, max_tokens=None) -> Iterator[str]:
        if not self.configured():
            raise ProviderUnavailable(self.name, "ANTHROPIC_API_KEY not set")
        body = self._body(model, messages, system, temperature, max_tokens, stream=True)
        try:
            with http_client() as c, c.stream(
                "POST", f"{settings.ANTHROPIC_BASE_URL}/v1/messages", headers=self._headers(), json=body
            ) as r:
                if r.status_code >= 400:
                    r.read()
                    self._raise_for(r)
                for payload in _sse_data_lines(r):
                    try:
                        ev = json.loads(payload)
                    except json.JSONDecodeError:
                        continue
                    if ev.get("type") == "content_block_delta":
                        t = ev.get("delta", {}).get("text")
                        if t:
                            yield t
        except httpx.HTTPError as e:
            raise _unavailable(self.name, e) from e


# --------------------------------------------------------------------- Ollama


class OllamaProvider(Provider):
    name = "ollama"
    supports_embeddings = True

    def configured(self) -> bool:
        url = settings.OLLAMA_BASE_URL
        if settings.is_production and url and urlparse(url).hostname in ("localhost", "127.0.0.1", "::1"):
            return False  # a hosted container has no Ollama on its own loopback: the default must not show up as a provider that is "down"
        return bool(url)

    def list_models(self) -> list[dict]:
        try:
            with http_client(5) as c:
                r = c.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
        except httpx.HTTPError as e:
            raise ProviderUnavailable(self.name, f"Ollama not reachable: {e}") from e
        self._raise_for(r)
        return [
            {"id": m["name"], "methods": [], "created": None, "size": m.get("size", 0), "family": m.get("details", {}).get("family", "")}
            for m in r.json().get("models", [])
        ]

    def _body(self, model, messages, system, temperature, max_tokens, json_mode, stream) -> dict:
        msgs = ([{"role": "system", "content": system}] if system else []) + [
            {"role": m.role, "content": m.content} for m in messages
        ]
        body: dict = {
            "model": model,
            "messages": msgs,
            "stream": stream,
            "options": {"temperature": temperature, "num_predict": max_tokens or settings.LLM_MAX_OUTPUT_TOKENS, "num_ctx": 8192},
        }
        if json_mode:
            body["format"] = "json"
        return body

    def generate(self, model, messages, *, system="", temperature=0.3, max_tokens=None, json_mode=False) -> LLMResult:
        t0 = time.monotonic()
        try:
            with http_client() as c:
                r = c.post(
                    f"{settings.OLLAMA_BASE_URL}/api/chat",
                    json=self._body(model, messages, system, temperature, max_tokens, json_mode, False),
                )
        except httpx.HTTPError as e:
            raise ProviderUnavailable(self.name, f"Ollama not reachable: {e}") from e
        self._raise_for(r)
        data = r.json()
        return LLMResult(
            (data.get("message") or {}).get("content", ""),
            self.name,
            model,
            int((time.monotonic() - t0) * 1000),
            {"prompt_tokens": data.get("prompt_eval_count"), "completion_tokens": data.get("eval_count")},
        )

    def stream(self, model, messages, *, system="", temperature=0.3, max_tokens=None) -> Iterator[str]:
        try:
            with http_client() as c, c.stream(
                "POST",
                f"{settings.OLLAMA_BASE_URL}/api/chat",
                json=self._body(model, messages, system, temperature, max_tokens, False, True),
            ) as r:
                if r.status_code >= 400:
                    r.read()
                    self._raise_for(r)
                for line in r.iter_lines():
                    if not line:
                        continue
                    try:
                        ev = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    t = (ev.get("message") or {}).get("content")
                    if t:
                        yield t
                    if ev.get("done"):
                        break
        except httpx.HTTPError as e:
            raise ProviderUnavailable(self.name, f"Ollama not reachable: {e}") from e

    def embed(self, model, texts, *, task="document") -> list[list[float]]:
        out: list[list[float]] = []
        with http_client(120) as c:
            for i in range(0, len(texts), 32):
                try:
                    r = c.post(f"{settings.OLLAMA_BASE_URL}/api/embed", json={"model": model, "input": texts[i : i + 32]})
                except httpx.HTTPError as e:
                    raise ProviderUnavailable(self.name, f"Ollama not reachable: {e}") from e
                self._raise_for(r)
                out.extend(r.json()["embeddings"])
        return out


PROVIDERS: dict[str, Provider] = {
    "xai": XAIProvider(),
    "groq": GroqProvider(),
    "gemini": GeminiProvider(),
    "openai": OpenAIProvider(),
    "anthropic": AnthropicProvider(),
    "ollama": OllamaProvider(),
}





