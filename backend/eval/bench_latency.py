"""Measure real latency of each configured provider/role with the same medical prompts.

Usage:  python -m eval.bench_latency [--repeat 2]
Prints a table; never prints credentials.
"""

from __future__ import annotations

import argparse
import statistics
import time

from app.ai.providers import PROVIDERS, ChatMessage
from app.ai.router import ROLES, registry

PROMPTS = {
    "simple": "In two sentences: what is the first-line treatment for anaphylaxis and where is it injected?",
    "reasoning": (
        "A 58-year-old man has 40 minutes of crushing chest pain, ST elevation in II, III, aVF, BP 82/50, clear lungs and raised JVP. "
        "Name the likely culprit artery, explain the haemodynamic problem and the single most appropriate next step. Be concise (under 120 words)."
    ),
    "arabic": "ما هو العلاج الأول لصدمة الحساسية المفرطة وأين يُحقن؟ أجب في جملتين.",
}


def bench(repeat: int) -> list[dict]:
    rows = []
    for pname, prov in PROVIDERS.items():
        if not prov.configured():
            continue
        for role in ROLES:
            model = registry.choose_model(pname, role)
            if not model:
                continue
            for label, prompt in PROMPTS.items():
                times, first, tokens = [], [], 0
                ok = True
                for _ in range(repeat):
                    try:
                        t0 = time.monotonic()
                        res = prov.generate(model, [ChatMessage("user", prompt)], max_tokens=400, temperature=0.2)
                        times.append(time.monotonic() - t0)
                        tokens += len(res.text.split())
                        t1 = time.monotonic()
                        it = prov.stream(model, [ChatMessage("user", prompt)], max_tokens=200, temperature=0.2)
                        next(it)
                        first.append(time.monotonic() - t1)
                        for _ in it:
                            pass
                    except Exception as e:  # noqa: BLE001
                        ok = False
                        rows.append({"provider": pname, "model": model, "role": role, "prompt": label, "error": type(e).__name__ + ": " + str(e)[:120]})
                        break
                if ok and times:
                    rows.append({"provider": pname, "model": model, "role": role, "prompt": label, "full_s": round(statistics.median(times), 2), "first_token_s": round(statistics.median(first), 2) if first else None, "words": tokens // repeat})
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=2)
    ap.add_argument("--only", default="", help="comma list of providers to benchmark")
    args = ap.parse_args()
    if args.only:
        keep = set(args.only.split(","))
        for name in list(PROVIDERS):
            if name not in keep:
                PROVIDERS[name] = type("Off", (), {"configured": lambda self: False})()  # type: ignore[assignment]
    for r in bench(args.repeat):
        print(r)
