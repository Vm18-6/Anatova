"""Live end-to-end check against a running ANATOVA server (real LLM, real PubMed/Europe PMC, real RAG).

Usage:  python -m eval.live_check [--base http://127.0.0.1:8010/api] [--email ... --password ...]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time

import httpx

CASES = [
    ("english-simple", "chat", "What is the first-line treatment for anaphylaxis and where is it injected?", {"must": [r"adrenaline|epinephrine", r"thigh"]}),
    ("english-reasoning", "chat", "A 64-year-old man with inferior STEMI is hypotensive with clear lungs and raised JVP. What is the haemodynamic problem and the next step?", {"must": [r"right ventric", r"fluid|saline"]}),
    ("arabic", "chat", "ما هو العلاج الأول لصدمة الحساسية المفرطة وأين يُحقن؟", {"must": [r"[؀-ۿ]{4,}", r"أدرينالين|إبينفرين|ادرينالين|الأدرينالين"]}),
    ("research", "research", "What do guidelines recommend as first-line treatment in anaphylaxis, and is there any disagreement between sources?", {"must": [r"adrenaline|epinephrine"]}),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8010/api")
    ap.add_argument("--email", default="premium@anatova.local")
    ap.add_argument("--password", default="Demo-Passw0rd!2026")
    args = ap.parse_args()
    c = httpx.Client(base_url=args.base, timeout=300)
    tok = c.post("/auth/login", json={"email": args.email, "password": args.password}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    status = c.get("/ai/status", headers=h).json()
    print("roles:", {r: [f"{x['provider']}/{x['model']}" for x in v] for r, v in status["roles"].items()})
    failures = 0
    for name, kind, q, expect in CASES:
        t0 = time.monotonic()
        if kind == "chat":
            r = c.post("/chat", headers=h, json={"message": q}).json()
            msg = r["message"]
            text, sources, meta = msg["content"], msg["citations"], msg["meta"]
            provider = f"{msg['provider']}/{msg['model']}"
            cit = meta.get("citation") or {}
        else:
            r = c.post("/research", headers=h, json={"query": q}).json()
            text, sources, provider = r["answer"], r["sources"], f"{r['provider']}/{r['model']}"
            cit = (r.get("diagnostics") or {}).get("citation") or {}
        dt = time.monotonic() - t0
        ok = all(re.search(p, text, re.I) for p in expect["must"])
        ids_ok = cit.get("clean", True)
        real = [s for s in sources if s.get("pmid") or s.get("url") or s.get("origin") == "seed"]
        failures += 0 if (ok and ids_ok) else 1
        print(f"\n[{name}] {'PASS' if ok and ids_ok else 'FAIL'}  {dt:.1f}s  model={provider}  sources={len(sources)} (traceable={len(real)})  cited={cit.get('cited_markers')}  removed_invalid={cit.get('invalid_markers_removed')}/{cit.get('unverified_identifiers_removed')}")
        print("   ", re.sub(r"\s+", " ", text)[:380])
        if kind == "research":
            print("    conflicts:", len(r.get("conflicts", [])), "| groups:", {k: len(v) for k, v in r["groups"].items()}, "| timings:", r["diagnostics"].get("timings"))
    print("\nlive check:", "OK" if not failures else f"{failures} FAILED")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
