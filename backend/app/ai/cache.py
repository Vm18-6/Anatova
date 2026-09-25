"""Two-level cache (in-process LRU + database) for deterministic, non-personal AI/search results."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections import OrderedDict
from datetime import timedelta
from typing import Any

from sqlalchemy import delete

from app.core.config import settings
from app.core.security import utcnow
from app.db import session as dbsession
from app.db.models import CacheEntry

logger = logging.getLogger("anatova.cache")

_MEM: OrderedDict[str, tuple[float, Any]] = OrderedDict()
_MEM_MAX = 512
_stats = {"hits": 0, "misses": 0}


def make_key(namespace: str, *parts: Any) -> str:
    raw = json.dumps([namespace, *parts], sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def cache_get(namespace: str, *parts: Any) -> Any | None:
    key = make_key(namespace, *parts)
    now = time.time()
    hit = _MEM.get(key)
    if hit and hit[0] > now:
        _MEM.move_to_end(key)
        _stats["hits"] += 1
        return hit[1]
    try:
        with dbsession.SessionLocal() as db:
            row = db.get(CacheEntry, key)
            if row and row.expires_at > utcnow():
                _remember(key, row.value, (row.expires_at - utcnow()).total_seconds())
                _stats["hits"] += 1
                return row.value
    except Exception as e:  # noqa: BLE001 - cache must never break a request
        logger.debug("cache get failed: %s", e)
    _stats["misses"] += 1
    return None


def cache_set(namespace: str, *parts: Any, value: Any, ttl: int | None = None) -> None:
    key = make_key(namespace, *parts)
    ttl = ttl or settings.CACHE_TTL_SECONDS
    _remember(key, value, ttl)
    try:
        with dbsession.SessionLocal() as db:
            row = db.get(CacheEntry, key)
            expires = utcnow() + timedelta(seconds=ttl)
            if row:
                row.value, row.expires_at = value, expires
            else:
                db.add(CacheEntry(key=key, namespace=namespace, value=value, expires_at=expires))
            db.commit()
    except Exception as e:  # noqa: BLE001
        logger.debug("cache set failed: %s", e)


def _remember(key: str, value: Any, ttl: float) -> None:
    _MEM[key] = (time.time() + ttl, value)
    _MEM.move_to_end(key)
    while len(_MEM) > _MEM_MAX:
        _MEM.popitem(last=False)


def purge_expired() -> int:
    try:
        with dbsession.SessionLocal() as db:
            res = db.execute(delete(CacheEntry).where(CacheEntry.expires_at < utcnow()))
            db.commit()
            return res.rowcount or 0
    except Exception:  # noqa: BLE001
        return 0


def clear_memory() -> None:
    _MEM.clear()


def stats() -> dict:
    total = _stats["hits"] + _stats["misses"]
    return {**_stats, "hit_rate": round(_stats["hits"] / total, 3) if total else 0.0, "memory_entries": len(_MEM)}
