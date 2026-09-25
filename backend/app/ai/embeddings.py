"""Embedding providers with automatic selection. Falls back to a local hashing embedder so RAG always works."""

from __future__ import annotations

import hashlib
import logging
import re
import threading
import time
import unicodedata
from dataclasses import dataclass

import numpy as np

from app.ai import cache
from app.ai.providers import PROVIDERS, ProviderError
from app.core.config import settings

logger = logging.getLogger("anatova.embeddings")

LOCAL_DIM = 512
_TOKEN = re.compile(r"\w+", re.UNICODE)


def normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


def local_hash_embed(text: str) -> np.ndarray:
    """Signed feature hashing over word uni/bi-grams and char tri-grams (deterministic, offline, multilingual)."""
    text = unicodedata.normalize("NFKC", text.lower())
    words = _TOKEN.findall(text)
    vec = np.zeros(LOCAL_DIM, dtype=np.float32)
    feats: list[tuple[str, float]] = [(w, 1.0) for w in words]
    feats += [(f"{a}_{b}", 0.7) for a, b in zip(words, words[1:])]
    for w in words:
        if len(w) >= 5:
            padded = f"#{w}#"
            feats += [(padded[i : i + 3], 0.25) for i in range(len(padded) - 2)]
    for f, weight in feats:
        h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
        vec[h % LOCAL_DIM] += weight * (1.0 if (h >> 40) & 1 else -1.0)
    # sublinear scaling dampens frequent terms
    vec = np.sign(vec) * np.log1p(np.abs(vec))
    return normalize(vec)


_MULTILINGUAL_HINTS = ("bge-m3", "multilingual", "-m3", "labse", "jina-embeddings-v3", "text-embedding-3", "text-embedding-004", "gemini-embedding", "embedding-001", "e5-m", "e5-large")


@dataclass
class Embedder:
    provider: str  # gemini | openai | ollama | local
    model: str

    @property
    def id(self) -> str:
        return f"{self.provider}:{self.model}"

    @property
    def multilingual(self) -> bool:
        """Whether the model is known to place the same meaning in different languages close together (cross-language retrieval)."""
        return self.provider != "local" and any(h in self.model.lower() for h in _MULTILINGUAL_HINTS)

    def embed(self, texts: list[str], task: str = "document") -> np.ndarray:
        if not texts:
            return np.zeros((0, LOCAL_DIM), dtype=np.float32)
        if self.provider == "local":
            return np.vstack([local_hash_embed(t) for t in texts])
        if task != "query":  # documents are persisted in the vector store instead of being cached
            return normalize(np.array(PROVIDERS[self.provider].embed(self.model, texts, task=task), dtype=np.float32))
        # queries: cache per text, so a repeated or shared query variant never triggers a second (possibly slow) embedding call
        found: dict[int, list[float]] = {}
        for i, t in enumerate(texts):
            hit = cache.cache_get("emb", self.id, t)
            if hit:
                found[i] = hit
        missing = [i for i in range(len(texts)) if i not in found]
        if missing:
            vecs = normalize(np.array(PROVIDERS[self.provider].embed(self.model, [texts[i] for i in missing], task=task), dtype=np.float32))
            for i, v in zip(missing, vecs):
                found[i] = v.tolist()
                cache.cache_set("emb", self.id, texts[i], value=found[i], ttl=86400)
        return np.array([found[i] for i in range(len(texts))], dtype=np.float32)


_state: dict = {"embedder": None, "at": 0.0, "failed_until": 0.0}
_lock = threading.Lock()


def _resolve() -> Embedder:
    from app.ai.router import registry  # local import: avoid cycle

    forced = settings.EMBEDDING_PROVIDER.strip().lower()
    if forced == "local":
        return Embedder("local", f"hash-{LOCAL_DIM}")
    order = [forced] if forced in PROVIDERS else ["gemini", "openai", "ollama"]
    for name in order:
        prov = PROVIDERS[name]
        if not prov.supports_embeddings or not prov.configured() or registry.tripped(name):
            continue
        if name == "gemini":
            model = settings.GEMINI_EMBEDDING_MODEL
            if not model:
                models, _ = registry.models("gemini")
                embeds = [m["id"] for m in models if "embedContent" in m.get("methods", []) or "embed" in m["id"].lower()]
                embeds.sort(key=lambda i: ("gemini-embedding" not in i, "-exp" in i, i))
                model = embeds[0] if embeds else ""
            if model:
                return Embedder("gemini", model)
        elif name == "openai":
            return Embedder("openai", settings.OPENAI_EMBEDDING_MODEL or "text-embedding-3-small")
        elif name == "ollama":
            models, _ = registry.models("ollama")
            want = settings.OLLAMA_EMBEDDING_MODEL
            installed = [m["id"] for m in models]
            match = next((i for i in installed if i == want or i.split(":")[0] == want.split(":")[0]), None)
            if match:
                return Embedder("ollama", match)
            embeddable = [i for i in installed if any(h in i.lower() for h in ("embed", "bge", "minilm", "nomic", "e5", "labse"))]
            alt = next((i for i in embeddable if any(h in i.lower() for h in _MULTILINGUAL_HINTS)), embeddable[0] if embeddable else None)  # prefer a multilingual model
            if alt:
                return Embedder("ollama", alt)
    return Embedder("local", f"hash-{LOCAL_DIM}")


def get_embedder(refresh: bool = False) -> Embedder:
    with _lock:
        e = _state["embedder"]
        if e is None or refresh or time.time() - _state["at"] > settings.MODEL_DISCOVERY_TTL_SECONDS:
            e = _resolve()
            _state.update(embedder=e, at=time.time())
        return e


def reset_embedder() -> None:
    with _lock:
        _state.update(embedder=None, at=0.0)


def embed_texts(texts: list[str], task: str = "document") -> tuple[np.ndarray, Embedder]:
    """Embed with the active embedder, degrading to the local embedder if the remote one fails."""
    emb = get_embedder()
    try:
        return emb.embed(texts, task), emb
    except ProviderError as e:
        logger.warning("embedding provider %s failed (%s); using local embedder", emb.id, e)
        from app.ai.router import registry

        registry.trip(emb.provider)
        reset_embedder()
        local = Embedder("local", f"hash-{LOCAL_DIM}")
        return local.embed(texts, task), local


def describe_embedder() -> dict:
    e = get_embedder()
    return {"provider": e.provider, "model": e.model, "semantic": e.provider != "local", "multilingual": e.multilingual}
