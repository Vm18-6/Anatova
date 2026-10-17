# Testing and evaluation

| Layer | Where | Network | What it proves |
|---|---|---|---|
| Backend unit + API | `backend/tests` (pytest, SQLite in memory, a `FakeLLM`; 594 pass, 21 live tests skipped) | none | auth, entitlements/quotas, RAG, research pipeline, citation validation, chat, MCQ, cases, OSCE, flashcards, plans, progress, admin, provider wire formats, redaction; **multilingual** retrieval/ranking/source classification (`test_multilingual`), **manual billing** (`test_manual_billing`: requests, admin review/activation/expiry, no IDOR surface, audit, frontend JSON contract), **production security** (`test_production_security`: validator, proxy IP, JWT/session revocation, CSRF/Origin, SSRF, uploads, injection, headers, body limits, log redaction) |
| Backend LIVE | `test_live_llm.py`, `test_live_multilingual.py` (`ANATOVA_LIVE=1`, marker `live`) | real provider API, PubMed, Europe PMC, OpenAlex, WHO IRIS, Ollama `bge-m3` | connection, model discovery, simple question, hard reasoning, RAG, PubMed, Europe PMC, citation validation, Arabic, English, fallback on a rejected key |
| Frontend unit | `frontend/src/test` (Vitest + Testing Library; 35 tests) | none | i18n integrity, citation rendering and XSS safety, API client (refresh, errors, SSE, `VITE_API_BASE_URL`), provenance panel, Subscription page and admin billing tab (manual flow), components |
| Production build | `npm run build` (type-check + bundle); CI also builds the Docker image and probes the Compose stack (**CI never run**) | none | the shipped artefact compiles and boots |
| Browser e2e | `frontend/e2e` (Playwright, 29 tests) | real backend + real AI | login, access gates, RTL, themes, mobile layout, MCQ/exam/case/OSCE/flashcards/plan flows, cited streaming answer, Arabic answer, search, admin console |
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

### Last full verification (this repository, Windows, PostgreSQL 16 portable, Groq)

* Backend hermetic: **618 passed, 23 skipped**. Frontend unit: **33 passed**; production build OK. Migrations up/down/up + `alembic check` on PostgreSQL 16: OK.
* Browser e2e (Edge, `RATE_LIMIT_AUTH_PER_MIN=400`): **18 passed, 1 skipped** (the admin-console test is skipped unless `E2E_ADMIN_EMAIL`/`E2E_ADMIN_PASSWORD` are set). Live multilingual suite (`ANATOVA_LIVE=1`): 8 passed. A cold live-search test needs a long timeout on a CPU-only machine (local `bge-m3` embeds new records slowly), and the demo Premium user must not be left on another UI language by an interrupted run (that made one test fail once; it passes on re-run).
* After the payment-processor removal (2026-10-02, Windows, SQLite): backend hermetic **594 passed, 21 skipped**; frontend unit **35 passed**; type-check OK; migrations `0007` up/down/up + `alembic check` OK on SQLite (not yet on PostgreSQL). Browser e2e and live suites not re-run.
* **Not run anywhere**: xAI, Tavily/Brave, Docker build, CI workflow, cloud deployment.
* Flake fixed: `test_adaptive_prefers_weak_subjects` depended on the picker's random jitter (about 1 failure in 15 runs) and is now deterministic.

Latency for the same chat pipeline, CPU-only local `qwen2.5:1.5b` via Ollama vs. hosted models: 68-240 s vs. 4-12 s per answer.

## Load test

`python scripts/load_test.py --base http://127.0.0.1:8010 --users 40 --seconds 60` (start the server with `RATE_LIMIT_ENABLED=false`, otherwise the per-IP limits answer 429). Every virtual learner registers and then loops through the everyday requests; `--ai N` also sends N tutor questions (spends provider quota). It prints requests per second, the error rate and p50/p95/p99 per endpoint, and exits non-zero above `--max-error-rate`.

Measured 2026-10-08 (4 cores, local PostgreSQL 16, the load generator on the same machine): 40 learners for 60 s = 3040 requests (48.5/s), 0 errors, median 450-970 ms and p95 620-1430 ms per endpoint (the server was saturated); 40 simultaneous registrations took a median 4.9 s because a bcrypt hash costs 0.36 s of CPU. **Not representative of the Render free plan** (a fraction of a core, a Neon round trip per query): expect roughly ten times slower there, and set `BCRYPT_ROUNDS=11` if sign-in feels slow. With the Groq free tier the AI answers are the bottleneck (about 6-8 per minute for the whole platform, see `GROQ_TPM_LIMIT` in docs/OPERATIONS.md), not the API.

## Type-check

`npm run typecheck` is `tsc -b`. Do **not** use `tsc --noEmit` in `frontend`: the root `tsconfig.json` only references the real projects, so that command checks nothing and always passes. `npm run build` and CI use `tsc -b`.

## Browser e2e

```powershell
$env:RATE_LIMIT_AUTH_PER_MIN = 400      # before starting the backend (see README)
.\scripts\dev.ps1                        # PostgreSQL + backend + frontend (5174)
cd frontend
$env:E2E_CHANNEL = "msedge"              # or: npx playwright install chromium and leave unset
$env:E2E_ADMIN_EMAIL = "..."; $env:E2E_ADMIN_PASSWORD = "..."   # optional: enables the admin test
npm run e2e
```

Tests sign in through the API per test (refresh tokens rotate, so shared storage state cannot be reused). They need the demo users (`python -m app.seed --demo`). Start the server with `NEW_USER_TRIAL_DAYS=0` (the access-gate tests expect FREE accounts to be FREE), `PAYMENTS_MODE=disabled` and a `MANUAL_BILLING_TELEGRAM_URL` (the subscription tests use the manual flow). Every test starts from an English, light-theme profile (`loginAs` resets it), so a run that was interrupted halfway does not poison the next one. Last run 2026-10-09, Edge, real Groq: 29 passed.

## Security and stress check, 2026-10-17

Automated: `bandit` (medium and above) and `pip-audit` found nothing, `npm audit --omit=dev` found 0 vulnerabilities, no secret in the code or its git history (the only match is a fake password in a test). The sweep tests (every non-public endpoint rejects anonymous calls, every admin endpoint rejects non-admins) cover the new endpoints too.

Found and fixed by the review and the stress test:
1. **Links that run code.** A lesson, source or question reference with a `javascript:` or `data:` address would run code in a learner's browser when clicked. The server now accepts only `http(s)` addresses (lessons, sources, document uploads, question references) and the web app only ever puts an `http(s)` address in a link (`frontend/src/lib/safeUrl.ts`).
2. **First-visit race (500 errors).** Many visitors on a fresh database all copied the shipped glossary terms at once and the losers got an error page. The copy is now at start-up, and a lost race is ignored.
3. **No limit on the public pages.** `/glossary` and `/sitemap.xml` read the database and had no rate limit; they now share the default per-address limit.

Stress (local PostgreSQL 16, one worker, the load generator on the same 4-core machine, so only a rough guide): 40 learners for 60 s = 2635 to 2770 requests (about 40/s), 0 errors; median 640-1000 ms and p95 0.9-1.8 s per endpoint with the machine saturated. 40 simultaneous registrations: median 5.7 s (bcrypt). A login flood of 254 attempts: 246 answered 429. 60 simultaneous visitors on an empty glossary: all 200. Migrations 0001 to 0016 run cleanly on an empty PostgreSQL. Not representative of the Render free plan.
