"""Regenerate docs/API.md from the FastAPI OpenAPI schema.

Run from the backend directory:  .venv\\Scripts\\python.exe ..\\scripts\\gen_api_docs.py
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.main import create_app  # noqa: E402

OPEN = {("POST", "/api/auth/register"), ("POST", "/api/auth/login"), ("POST", "/api/auth/refresh"), ("POST", "/api/auth/logout"), ("GET", "/api/health")}
FEATURE = {  # path prefix -> entitlement enforced server-side
    "/api/search": "search", "/api/research": "research", "/api/mcq/generate": "mcq_generate", "/api/questions": "question_bank", "/api/cases": "cases", "/api/case-attempts": "cases",
    "/api/osce": "osce", "/api/flashcards": "flashcards", "/api/study-plan": "study_plan", "/api/goals": "study_plan", "/api/study-sessions": "study_plan", "/api/progress/dashboard": "progress",
    "/api/progress/recommendations": "personalization", "/api/drugs": "sources", "/api/sources": "sources",
}


def main() -> None:
    spec = create_app().openapi()
    groups: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            if method.upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
                continue
            tag = (op.get("tags") or ["other"])[0]
            if path.startswith("/api/admin"):
                access = "admin"
            elif (method.upper(), path) in OPEN:
                access = "public"
            else:
                need = next((f for p, f in sorted(FEATURE.items(), key=lambda kv: -len(kv[0])) if path.startswith(p)), None)
                access = f"signed-in; `{need}`" if need else "signed-in"
            summary = (op.get("summary") or "").replace("|", "/")
            groups[tag].append((method.upper(), path.removeprefix("/api"), access, summary))
    out = [
        "# ANATOVA 2.0 - HTTP API",
        "",
        "Generated from the running application's OpenAPI schema (`scripts/gen_api_docs.py`). The interactive version is served at `/docs` when `ENVIRONMENT != production`.",
        "",
        "All paths are prefixed with `/api`. Authenticated calls send `Authorization: Bearer <access token>`; the refresh token lives in an httpOnly cookie.",
        "Feature-gated endpoints answer `403 {code: upgrade_required}` when the plan lacks the entitlement and `429 {code: quota_exceeded}` when a daily quota is used up.",
        "Streaming endpoints (`/chat/stream`, `/chat/regenerate/stream`, `/search/stream`, `/research/stream`) return Server-Sent Events: `meta`, `status`, `sources`, `token`, `done`, `error`.",
        "",
    ]
    for tag in sorted(groups):
        out += [f"## {tag}", "", "| Method | Path | Access | Summary |", "|---|---|---|---|"]
        out += [f"| {m} | `{p}` | {a} | {s} |" for m, p, a, s in sorted(groups[tag], key=lambda r: (r[1], r[0]))]
        out.append("")
    dest = ROOT / "docs" / "API.md"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text("\n".join(out), encoding="utf-8")
    print(f"wrote {dest} ({sum(len(v) for v in groups.values())} endpoints)")


if __name__ == "__main__":
    main()
