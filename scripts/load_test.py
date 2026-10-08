"""A small load test for the API: many virtual learners using the study features at once.

    backend\\.venv\\Scripts\\python.exe scripts\\load_test.py --base http://127.0.0.1:8010 --users 40 --seconds 60

Every virtual learner registers its own account, then loops through the everyday requests (dashboard, subjects, question bank, a practice
session with answers, flashcards, drugs, lessons, the roadmap, exams, cases). Nothing here calls the AI provider unless `--ai N` is given: then
N learners also ask the tutor one question each, which spends real provider quota.

Run it against a server started with RATE_LIMIT_ENABLED=false (otherwise the per-IP limits answer 429 to almost everything, which is the
limiter working, not the app). The report shows requests per second, error rate and the 50th/95th/99th percentile of the response time per
endpoint. The result is only as meaningful as the machine and the database it runs against: a laptop with SQLite says little about the Render
free plan (a fraction of a CPU) with Neon (a network round trip per query).
"""

from __future__ import annotations

import argparse
import asyncio
import random
import statistics
import time
from collections import defaultdict

import httpx

PASSWORD = "Load-Test-Passw0rd!2026"


class Stats:
    def __init__(self) -> None:
        self.times: dict[str, list[float]] = defaultdict(list)
        self.errors: dict[str, list[str]] = defaultdict(list)

    def add(self, name: str, seconds: float, status: int) -> None:
        self.times[name].append(seconds)
        if status >= 400:
            self.errors[name].append(str(status))


async def call(client: httpx.AsyncClient, stats: Stats, name: str, method: str, url: str, **kw):
    t0 = time.perf_counter()
    try:
        r = await client.request(method, url, **kw)
        stats.add(name, time.perf_counter() - t0, r.status_code)
        return r
    except httpx.HTTPError as e:
        stats.add(name, time.perf_counter() - t0, 599)
        stats.errors[name][-1] = type(e).__name__
        return None


async def learner(i: int, base: str, stats: Stats, deadline: float, ask_ai: bool) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=60, verify=not base.startswith("http://")) as c:  # building a TLS context per client costs ~1 s of CPU and would stall the whole test
        email = f"load.{int(time.time())}.{i}.{random.randrange(10**6)}@example.com"
        r = await call(c, stats, "register", "POST", "/api/auth/register", json={"email": email, "password": PASSWORD, "full_name": f"Load {i}", "language": "en", "level": "student"})
        if r is None or r.status_code >= 400:
            return
        c.headers["Authorization"] = "Bearer " + r.json()["access_token"]
        if ask_ai:
            await call(c, stats, "chat (AI)", "POST", "/api/chat", json={"message": "What is the first-line treatment of anaphylaxis?"})
        while time.time() < deadline:
            await call(c, stats, "GET /auth/me", "GET", "/api/auth/me")
            await call(c, stats, "GET /subjects", "GET", "/api/subjects")
            await call(c, stats, "GET /progress/dashboard", "GET", "/api/progress/dashboard")
            await call(c, stats, "GET /questions", "GET", "/api/questions", params={"limit": 20})
            await call(c, stats, "GET /drugs", "GET", "/api/drugs", params={"q": "aspirin"})
            await call(c, stats, "GET /lessons", "GET", "/api/lessons")
            await call(c, stats, "GET /roadmap", "GET", "/api/roadmap")
            await call(c, stats, "GET /exams", "GET", "/api/exams")
            await call(c, stats, "GET /cases", "GET", "/api/cases")
            await call(c, stats, "GET /flashcards/stats", "GET", "/api/flashcards/stats")
            s = await call(c, stats, "POST /practice/sessions", "POST", "/api/practice/sessions", json={"mode": "practice", "count": 3})
            if s is not None and s.status_code < 400:
                sess = s.json()
                for q in sess.get("questions", [])[:3]:
                    await call(c, stats, "POST /questions/{id}/answer", "POST", f"/api/questions/{q['id']}/answer", json={"selected_key": "A", "session_id": sess.get("id")})
                await call(c, stats, "POST /practice/sessions/{id}/finish", "POST", f"/api/practice/sessions/{sess.get('id')}/finish")
            await asyncio.sleep(random.uniform(0.2, 1.0))  # a person reads before the next click


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(len(s) * p))] * 1000


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--users", type=int, default=30)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--ai", type=int, default=0, help="how many learners also ask the tutor one question (spends provider quota)")
    ap.add_argument("--max-error-rate", type=float, default=0.01)
    a = ap.parse_args()
    stats = Stats()
    deadline = time.time() + a.seconds
    t0 = time.time()
    await asyncio.gather(*(learner(i, a.base, stats, deadline, i < a.ai) for i in range(a.users)))
    elapsed = time.time() - t0
    total = sum(len(v) for v in stats.times.values())
    bad = sum(len(v) for v in stats.errors.values())
    print(f"{a.users} learners for {elapsed:.0f}s: {total} requests ({total / elapsed:.1f}/s), {bad} errors ({100 * bad / max(1, total):.2f}%)")
    print(f"{'endpoint':38} {'n':>6} {'err':>5} {'p50 ms':>8} {'p95 ms':>8} {'p99 ms':>8} {'max ms':>8}")
    for name in sorted(stats.times):
        v = stats.times[name]
        print(f"{name:38} {len(v):6} {len(stats.errors[name]):5} {statistics.median(v) * 1000:8.0f} {pct(v, .95):8.0f} {pct(v, .99):8.0f} {max(v) * 1000:8.0f}")
    for name, errs in stats.errors.items():
        if errs:
            print(f"  errors on {name}: {dict((e, errs.count(e)) for e in set(errs))}")
    return 0 if bad / max(1, total) <= a.max_error_rate else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
