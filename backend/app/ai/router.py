"""Model discovery, role-based routing (reasoning / research / fast), fallback and circuit breaking."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass

from app.ai import cache
from app.ai.providers import (
    BudgetExceeded,
    PROVIDERS,
    ChatMessage,
    LLMResult,
    ProviderError,
    ProviderUnavailable,
)
from app.core.config import settings

logger = logging.getLogger("anatova.ai")

ROLES = ("reasoning", "research", "fast")
BREAKER_SECONDS = 60


class AIUnavailable(Exception):
    """No configured provider could serve the request."""


# --------------------------------------------------------------------------- selection heuristics

_EXCLUDE_COMMON = (
    "image", "tts", "live", "embed", "aqa", "learnlm", "gemma", "robotics", "computer", "audio", "vision",
    "imagen", "veo", "realtime", "transcribe", "moderation", "search", "instruct", "codex", "diarize",
    "deep-research", "customtools", "whisper", "dall", "davinci", "babbage", "sora",
)


def _num(m: re.Match | None) -> float:
    return float(m.group(1)) if m else 0.0


def _is_dated_snapshot(mid: str) -> int:
    return 1 if re.search(r"(-\d{3,4}$|-\d{2}-\d{2}$|-\d{8}$|-\d{4}-\d{2}-\d{2}$)", mid) else 0


def _gemini_candidates(models: list[dict]) -> list[dict]:
    out = []
    for m in models:
        mid = m["id"].lower()
        if not mid.startswith("gemini") or any(x in mid for x in _EXCLUDE_COMMON):
            continue
        if m.get("methods") and "generateContent" not in m["methods"]:
            continue
        tier = "pro" if "-pro" in mid else "flash-lite" if "flash-lite" in mid else "flash" if "flash" in mid else "other"
        stab = 0 if "exp" in mid else 1 if "preview" in mid else 2
        key = (_num(re.search(r"gemini-(\d+(?:\.\d+)?)", mid)), -_is_dated_snapshot(mid), stab, -len(mid))
        out.append({"id": m["id"], "tier": tier, "key": key})
    return out


def _openai_candidates(models: list[dict]) -> list[dict]:
    out = []
    for m in models:
        mid = m["id"].lower()
        if not re.match(r"^(gpt-\d|o\d|chatgpt)", mid) or any(x in mid for x in _EXCLUDE_COMMON) or mid.endswith("-pro"):
            continue
        if mid.startswith("o"):
            version = 4.0 + _num(re.match(r"o(\d+)", mid)) / 100
        else:
            version = _num(re.match(r"gpt-(\d+(?:\.\d+)?)", mid))
        tier = "nano" if "nano" in mid else "mini" if "mini" in mid else "full"
        key = (version, -_is_dated_snapshot(mid), 1 if "preview" not in mid else 0, -len(mid))
        out.append({"id": m["id"], "tier": tier, "key": key})
    return out


def _anthropic_candidates(models: list[dict]) -> list[dict]:
    out = []
    for m in models:
        mid = m["id"].lower()
        if not mid.startswith("claude"):
            continue
        tier = "opus" if "opus" in mid else "sonnet" if "sonnet" in mid else "haiku" if "haiku" in mid else "other"
        ver = re.findall(r"(\d+)(?:[-.](\d))?", mid.split("-", 1)[-1])
        ver_num = float(f"{ver[0][0]}.{ver[0][1] or 0}") if ver else 0.0
        out.append({"id": m["id"], "tier": tier, "key": (str(m.get("created") or ""), ver_num, -len(mid))})
    return out


_GROK_EXCLUDE = ("image", "imagine", "vision", "video", "voice", "audio", "embed", "code", "tts", "stt")
_GROQ_EXCLUDE = ("whisper", "orpheus", "guard", "safeguard", "tts", "playai", "distil", "embed", "compound")


def _xai_candidates(models: list[dict]) -> list[dict]:
    """Grok naming: grok-<version>[-mini|-fast][-reasoning|-non-reasoning][-<date>]. Newest full model = reasoning role."""
    out = []
    for m in models:
        mid = m["id"].lower()
        if not mid.startswith("grok") or any(x in mid for x in _GROK_EXCLUDE):
            continue
        tier = "nano" if "mini" in mid else "mini" if "fast" in mid else "full"
        version = _num(re.search(r"grok-(\d+(?:\.\d+)?)", mid))
        out.append({"id": m["id"], "tier": tier, "key": (version, -_is_dated_snapshot(mid), 0 if "non-reasoning" in mid else 1, -len(mid))})
    return out


def _groq_candidates(models: list[dict]) -> list[dict]:
    """GroqCloud hosts open-weight models; tier by parameter count parsed from the id (bigger = stronger)."""
    out = []
    for m in models:
        mid = m["id"].lower()
        if any(x in mid for x in _GROQ_EXCLUDE) or m.get("active") is False:
            continue
        size = _num(re.search(r"(\d+(?:\.\d+)?)b\b", mid)) or 30.0
        if (m.get("context") or 0) and m["context"] < 8000 and size < 30:
            continue  # tiny-context models cannot hold retrieved evidence
        tier = "full" if size >= 60 else "mini" if size >= 22 else "nano"
        out.append({"id": m["id"], "tier": tier, "key": (size, -len(mid))})
    return out

def _best(cands: list[dict], tiers: tuple[str, ...], bad: set[str]) -> str | None:
    for tier in tiers:
        pool = [c for c in cands if c["tier"] == tier and c["id"] not in bad]
        if pool:
            return max(pool, key=lambda c: c["key"])["id"]
    return None


_ROLE_TIERS = {
    "xai": {"reasoning": ("full", "mini", "nano"), "research": ("mini", "full", "nano"), "fast": ("nano", "mini", "full")},
    "groq": {"reasoning": ("full", "mini", "nano"), "research": ("mini", "full", "nano"), "fast": ("nano", "mini", "full")},
    "gemini": {"reasoning": ("pro", "flash"), "research": ("flash", "pro"), "fast": ("flash-lite", "flash", "pro")},
    "openai": {"reasoning": ("full", "mini"), "research": ("mini", "full"), "fast": ("nano", "mini", "full")},
    "anthropic": {"reasoning": ("opus", "sonnet", "haiku"), "research": ("sonnet", "opus", "haiku"), "fast": ("haiku", "sonnet", "opus")},
}
_CANDIDATES = {"xai": _xai_candidates, "groq": _groq_candidates, "gemini": _gemini_candidates, "openai": _openai_candidates, "anthropic": _anthropic_candidates}
_EMBED_HINTS = ("embed", "bge", "minilm", "nomic", "e5", "gte", "arctic-embed")


# --------------------------------------------------------------------------- registry


@dataclass
class ModelChoice:
    provider: str
    model: str
    role: str


class Registry:
    def __init__(self) -> None:
        self._models: dict[str, tuple[float, list[dict], str]] = {}
        self._breaker: dict[str, float] = {}
        self._bad: dict[str, set[str]] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._models.clear()
            self._breaker.clear()
            self._bad.clear()

    # -- discovery
    def models(self, provider: str, force: bool = False) -> tuple[list[dict], str]:
        now = time.time()
        with self._lock:
            hit = self._models.get(provider)
        if hit and not force and now - hit[0] < settings.MODEL_DISCOVERY_TTL_SECONDS:
            return hit[1], hit[2]
        prov = PROVIDERS[provider]
        try:
            models, err = prov.list_models(), ""
        except ProviderError as e:
            models, err = [], str(e)
        with self._lock:
            # keep short negative caching so a down provider is not probed on every request
            self._models[provider] = (now if models else now - settings.MODEL_DISCOVERY_TTL_SECONDS + 20, models, err)
        return models, err

    # -- circuit breaker
    def trip(self, provider: str, model: str | None = None, seconds: float = BREAKER_SECONDS) -> None:
        """Open the circuit for a whole provider (outage/auth) or for a single model (rate limit)."""
        self._breaker[f"{provider}:{model}" if model else provider] = time.time() + seconds

    def tripped(self, provider: str, model: str | None = None) -> bool:
        now = time.time()
        if self._breaker.get(provider, 0) > now:
            return True
        return bool(model) and self._breaker.get(f"{provider}:{model}", 0) > now

    def mark_bad(self, provider: str, model: str) -> None:
        self._bad.setdefault(provider, set()).add(model)

    # -- role -> model
    def choose_model(self, provider: str, role: str) -> str | None:
        explicit = getattr(settings, f"{provider.upper()}_{role.upper()}_MODEL", "") or getattr(settings, f"{provider.upper()}_MODEL", "") or ""
        bad = set(self._bad.get(provider, set()))
        if explicit and explicit not in bad and not self.tripped(provider, explicit):
            return explicit
        models, _ = self.models(provider)
        if not models:
            return None
        bad |= {m["id"] for m in models if self.tripped(provider, m["id"])}  # rate-limited models are skipped for a while
        if provider == "ollama":
            usable = [m for m in models if not any(h in m["id"].lower() for h in _EMBED_HINTS) and m["id"] not in bad]
            if not usable:
                return None
            usable.sort(key=lambda m: m.get("size") or 0)
            return (usable[0] if role == "fast" else usable[-1])["id"]
        cands = _CANDIDATES[provider](models)
        return _best(cands, _ROLE_TIERS[provider][role], bad)

    def provider_order(self, role: str) -> list[str]:
        explicit = getattr(settings, f"{role.upper()}_PROVIDER", "").strip().lower()
        primary = explicit or (settings.AI_PROVIDER.strip().lower() if settings.AI_PROVIDER.lower() != "auto" else "")
        order = ([primary] if primary in PROVIDERS else []) + [p for p in settings.fallback_order if p in PROVIDERS]
        seen: list[str] = []
        for p in order:
            if p not in seen:
                seen.append(p)
        return seen

    def candidates(self, role: str) -> list[ModelChoice]:
        out = []
        for name in self.provider_order(role):
            prov = PROVIDERS[name]
            if not prov.configured() or self.tripped(name):
                continue
            model = self.choose_model(name, role)
            if model:
                out.append(ModelChoice(name, model, role))
        return out

    # -- reporting
    def health(self, force: bool = False) -> dict:
        report: dict = {"configured_default": settings.AI_PROVIDER, "providers": {}, "roles": {}}
        for name, prov in PROVIDERS.items():
            entry = {"configured": prov.configured(), "reachable": False, "error": "", "model_count": 0, "circuit_open": self.tripped(name)}
            if prov.configured():
                models, err = self.models(name, force=force)
                entry.update(reachable=bool(models), error=err, model_count=len(models))
            report["providers"][name] = entry
        for role in ROLES:
            c = self.candidates(role)
            report["roles"][role] = [{"provider": x.provider, "model": x.model} for x in c]
        from app.ai.embeddings import describe_embedder

        report["embedding"] = describe_embedder()
        report["extractive_fallback"] = not any(report["roles"][r] for r in ROLES)
        return report


registry = Registry()


def has_llm() -> bool:
    return any(registry.candidates(r) for r in ROLES)


def primary_is_local() -> bool:
    c = registry.candidates("reasoning")
    return bool(c) and c[0].provider == "ollama"


# --------------------------------------------------------------------------- calling with fallback


BUDGET_WAIT_SECONDS = 10.0
BUDGET_RETRY_EVERY = 1.5


def _handle_failure(choice: ModelChoice, exc: ProviderError) -> None:
    if isinstance(exc, BudgetExceeded):
        logger.info("LLM budget spent on %s/%s: %s", choice.provider, choice.model, exc)
        return  # no request was made and the budget refills as calls finish: the model is not broken, so it is not taken out of rotation
    if exc.status == 413 or (exc.status == 429 and "too large" in str(exc).lower()):
        pass  # this one request is too big for the model's per-minute limit; smaller requests to it are fine, so the model stays available
    elif exc.status == 429:
        # Rate limits are per model/tier: back off just that model so the router tries a sibling model of the same provider first.
        registry.trip(choice.provider, choice.model, seconds=min(90.0, max(5.0, (exc.retry_after or 20.0) + 1)))
    elif isinstance(exc, ProviderUnavailable) or (exc.status and (exc.status >= 500 or exc.status in (401, 403))):
        registry.trip(choice.provider)
    elif exc.status in (400, 404):
        registry.mark_bad(choice.provider, choice.model)
    else:
        registry.trip(choice.provider)
    logger.warning("LLM call failed on %s/%s: %s", choice.provider, choice.model, exc)


def _role_chain(role: str, allow_downgrade: bool) -> list[ModelChoice]:
    chain = registry.candidates(role)
    if allow_downgrade:
        order = {"reasoning": ("research", "fast"), "research": ("reasoning", "fast"), "fast": ("research", "reasoning")}[role]
        for r in order:
            chain += [c for c in registry.candidates(r) if all((c.provider, c.model) != (x.provider, x.model) for x in chain)]
    return chain


def _retry_transient(fn):
    """Run `fn`; if the connection to the provider dropped (a transient transport error), run it once more before giving up on that model."""
    try:
        return fn()
    except ProviderError as e:
        if not getattr(e, "transient", False):
            raise
        logger.info("transient connection error, retrying once: %s", e)
        time.sleep(0.4)
        return fn()


def _budget_waits():
    """Attempts at a call. When every model is only out of per-minute budget (calls in flight will free it within seconds), the call waits and
    tries again for up to BUDGET_WAIT_SECONDS instead of dropping the learner to an extractive summary at once."""
    deadline = time.monotonic() + BUDGET_WAIT_SECONDS
    n = 0
    while True:
        yield n
        n += 1
        if time.monotonic() + BUDGET_RETRY_EVERY > deadline:
            return
        time.sleep(BUDGET_RETRY_EVERY)


def _spend_budget() -> None:
    if settings.GLOBAL_DAILY_LLM_CALLS > 0:
        from app.services import ai_budget  # imported here: the service needs the database, the router must stay importable without it

        if not ai_budget.try_consume():
            raise AIUnavailable("The platform's daily AI capacity is used up; it renews at 00:00 UTC.")


def complete(
    role: str,
    messages: list[ChatMessage],
    *,
    system: str = "",
    temperature: float = 0.3,
    max_tokens: int | None = None,
    json_mode: bool = False,
    cache_ttl: int | None = None,
    allow_downgrade: bool = True,
) -> LLMResult:
    chain = _role_chain(role, allow_downgrade)
    if not chain:
        raise AIUnavailable("No AI provider is configured or reachable.")
    ckey = None
    if cache_ttl:
        ckey = ("complete", role, system, [(m.role, m.content) for m in messages], temperature, json_mode, max_tokens)
        hit = cache.cache_get("llm", *ckey)
        if hit:
            return LLMResult(hit["text"], hit["provider"], hit["model"], 0, {"cached": True})
    _spend_budget()
    last: Exception | None = None
    for attempt in _budget_waits():
        failures: list[ProviderError] = []
        for choice in chain:
            try:
                res = _retry_transient(lambda c=choice: PROVIDERS[c.provider].generate(
                    c.model, messages, system=system, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode
                ))
                if not res.text.strip():
                    raise ProviderError(choice.provider, "empty completion")
                if ckey:
                    cache.cache_set("llm", *ckey, value={"text": res.text, "provider": res.provider, "model": res.model}, ttl=cache_ttl)
                return res
            except ProviderError as e:
                _handle_failure(choice, e)
                failures.append(e)
        last = failures[-1] if failures else None
        if not (failures and all(isinstance(e, BudgetExceeded) for e in failures)):
            break  # a real failure: waiting would not help
    raise AIUnavailable(str(last) if last else "no provider")


class StreamHandle:
    """Iterable of text deltas that exposes the provider/model actually used."""

    def __init__(self, gen: Iterator[str], choice: ModelChoice, first: str):
        self.provider, self.model = choice.provider, choice.model
        self._gen, self._first = gen, first

    def __iter__(self) -> Iterator[str]:
        yield self._first
        yield from self._gen


def stream(
    role: str,
    messages: list[ChatMessage],
    *,
    system: str = "",
    temperature: float = 0.3,
    max_tokens: int | None = None,
    allow_downgrade: bool = True,
) -> StreamHandle:
    chain = _role_chain(role, allow_downgrade)
    if not chain:
        raise AIUnavailable("No AI provider is configured or reachable.")
    _spend_budget()
    last: Exception | None = None
    for attempt in _budget_waits():
        failures: list[Exception] = []
        for choice in chain:
            try:
                def start(c=choice):
                    g = PROVIDERS[c.provider].stream(c.model, messages, system=system, temperature=temperature, max_tokens=max_tokens)
                    return g, next(g)

                gen, first = _retry_transient(start)
                return StreamHandle(gen, choice, first)
            except StopIteration:
                failures.append(ProviderError(choice.provider, "empty stream"))
            except ProviderError as e:
                _handle_failure(choice, e)
                failures.append(e)
        last = failures[-1] if failures else None
        if not (failures and all(isinstance(e, BudgetExceeded) for e in failures)):
            break
    raise AIUnavailable(str(last) if last else "no provider")


# --------------------------------------------------------------------------- JSON helper


def parse_json_loose(text: str):
    """Extract a JSON value from model output that may contain fences or commentary."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.I)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        i, j = t.find(open_c), t.rfind(close_c)
        if i != -1 and j > i:
            try:
                return json.loads(t[i : j + 1])
            except json.JSONDecodeError:
                continue
    return None


def complete_json(role: str, messages: list[ChatMessage], *, system: str = "", cache_ttl: int | None = None, **kw):
    """Returns (parsed_json | None, LLMResult | None). Never raises AIUnavailable."""
    try:
        res = complete(role, messages, system=system, json_mode=True, temperature=kw.pop("temperature", 0.1), cache_ttl=cache_ttl, **kw)
    except AIUnavailable:
        return None, None
    return parse_json_loose(res.text), res


# --------------------------------------------------------------------------- cost-aware role routing

_HARD_HINTS = re.compile(
    r"differential|pathophysiolog|management|manage\b|guideline|mechanism|compare|versus|\bvs\b|contraindicat|"
    r"interaction|work[- ]?up|approach to|next (best )?step|most appropriate|complicat|prognos|staging|algorithm|"
    r"\d+[- ]year[- ]old|haemodynamic|hemodynamic|hypotens|shock|why does|explain why|"
    r"дифференц|патофизиолог|лечени|differentialdiagnose|therapie|pathophysiologie|تشخيص تفريقي|آلية|علاج",
    re.I,
)
_SIMPLE_HINTS = re.compile(r"^(what is|define|definition of|meaning of|what does .* stand for|ما هو|что такое|was ist)\b", re.I)


def select_role(question: str, *, level: str = "student", plan: str = "PREMIUM", force_hard: bool = False) -> str:
    """Route to the cheapest adequate model. FREE plans never use the strongest tier."""
    q = question.strip()
    words = len(q.split())
    if force_hard:
        role = "reasoning"
    elif words <= 8 and _SIMPLE_HINTS.search(q):
        role = "fast"
    elif _HARD_HINTS.search(q) or words > 40 or level in ("resident", "doctor") and words > 12:
        role = "reasoning"
    else:
        role = "research"
    if plan == "FREE" and role == "reasoning":
        role = "research"
    return role

