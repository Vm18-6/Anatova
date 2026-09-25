# Testing and evaluation

| Layer | Where | Network | What it proves |
|---|---|---|---|
| Backend unit + API | `backend/tests` (pytest, SQLite in memory, a `FakeLLM`) | none | auth, entitlements/quotas, RAG, research pipeline, citation validation, chat, MCQ, cases, OSCE, flashcards, plans, progress, admin, provider wire formats, redaction |
| Backend LIVE | `backend/tests/test_live_llm.py` (`ANATOVA_LIVE=1`, marker `live`) | real provider API, PubMed, Europe PMC | connection, model discovery, simple question, hard reasoning, RAG, PubMed, Europe PMC, citation validation, Arabic, English, fallback on a rejected key |
| Frontend unit | `frontend/src/test` (Vitest + Testing Library) | none | i18n integrity, citation rendering and XSS safety, API client (refresh, errors, SSE), components |
| Browser e2e | `frontend/e2e` (Playwright) | real backend + real AI | login, access gates, RTL, themes, mobile layout, MCQ/exam/case/OSCE/flashcards/plan flows, cited streaming answer, Arabic answer, search, admin console |
| AI evaluation | `backend/eval` | real model + retrieval | accuracy, retrieval quality, citation integrity, hallucination, language, consistency, latency |

Run everything with `.\scripts\test.ps1 [-Live] [-E2E] [-Eval]`.

## Hermetic backend tests

They never call an external service: provider transport is replaced by `httpx.MockTransport`, key variables are neutralised in `conftest.py`, the LLM is a scripted `FakeLLM`. Live tests keep the real keys and are skipped unless `ANATOVA_LIVE=1`.

## AI evaluation (`python -m eval.run`)

Dataset: `backend/eval/dataset.json` - 12 questions incl. safety traps (a request for an unsourced drug dose, a request for references the model could invent), an Arabic and a German question. Metrics per run, written to `backend/eval/reports/*.json|md`:

* **factual accuracy** - share of expected key facts in the answer; **hallucination** - forbidden statements present + fabricated identifiers/dose-like numbers
* **retrieval** - hit@3, hit@8, MRR of the expected source (no LLM involved)
* **citation correctness** - markers and identifiers the raw model output emitted that could not be resolved (caught by the validator before display), plus coverage
* **language** - answer in the question's language; **consistency** - agreement of facts between repeated runs; **latency** - mean / p95

Reference run (final build; Groq free tier, PostgreSQL knowledge base, live literature search off; 12 questions): factual accuracy 0.92, retrieval hit@3 0.92 / hit@8 1.00 / MRR 0.90, citation coverage 0.79, language correct 1.00, hallucination rate 0.0, fabricated identifiers in final answers 0, consistency 0.79, latency mean 5.6 s / p95 6.7 s. During this run the free tier repeatedly answered HTTP 429 (per-minute token limits); the router absorbed them by falling back to a sibling model, and all 12 questions received a model-written answer (none degraded to the extractive fallback). An earlier run of the same harness scored accuracy 0.95, hit@3 1.00 and coverage 0.57 - the variation between runs is model non-determinism, so treat single runs as indicative. The one hit@3 miss is the Arabic question (the expected source ranked 4th-8th after query translation); the two accuracy dips are `warfarin-reversal` (0.5) and `stemi-rv-infarct` (0.67), where the model omitted one of the expected facts.

Latency for the same chat pipeline, CPU-only local `qwen2.5:1.5b` via Ollama vs. hosted models: 68-240 s vs. 4-12 s per answer.

## Browser e2e

```powershell
$env:RATE_LIMIT_AUTH_PER_MIN = 400      # before starting the backend (see README)
.\scripts\dev.ps1                        # PostgreSQL + backend + frontend (5174)
cd frontend
$env:E2E_CHANNEL = "msedge"              # or: npx playwright install chromium and leave unset
$env:E2E_ADMIN_EMAIL = "..."; $env:E2E_ADMIN_PASSWORD = "..."   # optional: enables the admin test
npm run e2e
```

Tests sign in through the API per test (refresh tokens rotate, so shared storage state cannot be reused). They need the demo users (`python -m app.seed --demo`).
