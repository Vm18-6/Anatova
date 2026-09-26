# ANATOVA 2.0

Evidence-grounded AI medical learning platform. A tutor that answers with **inspectable citations**, plus medical search and research, MCQ banks and exams, interactive clinical cases, OSCE with an AI patient, spaced-repetition flashcards, study plans and progress analytics - in English, Arabic (RTL), Russian and German.

* **Backend** FastAPI + SQLAlchemy 2 + Alembic, PostgreSQL 16 (SQLite for hermetic tests)
* **Frontend** React 19 + TypeScript + Vite (custom design system, light/dark, RTL)
* **AI** provider abstraction: xAI Grok, Groq, Gemini, OpenAI, Anthropic, Ollama - automatic model discovery, role-based routing, circuit breakers, graceful fallback to an extractive answer
* **Retrieval** hybrid BM25 + vector search over a local knowledge base, plus live PubMed, Europe PMC, OpenAlex and WHO IRIS; multilingual (EN/DE/RU/AR) trusted-source registry, 7-factor source ranking, evidence classification, citation validation, conflict detection, full provenance (answer -> citation -> passage -> document -> source)
* **Billing** FREE / PRO / PREMIUM enforced by the backend; provider-agnostic payments (Stripe or Paddle, chosen by `PAYMENT_PROVIDER`) where signed webhooks are the only source of truth for entitlements
* **Operations** production start-up validator, JSON logs, health/readiness/metrics, Dockerfile, Compose, CI workflow, $0-first Cloud Run + Neon deployment script

> ANATOVA is an educational tool. It is not a medical device and does not give individual medical advice.

## Quick start (Windows)

Prerequisites: Python 3.12+, Node.js 20+, PowerShell. No Docker and no administrator rights are needed.

```powershell
.\scripts\setup.ps1 -Demo      # venv, dependencies, .env, portable PostgreSQL, migrations, seed, demo users, frontend build
notepad .env                    # add at least one AI provider key (see "AI providers")
.\scripts\dev.ps1               # backend :8010 + frontend :5174  ->  http://127.0.0.1:5174
# or one process serving UI + API:
.\scripts\start.ps1             #                                   ->  http://127.0.0.1:8010
```

`setup.ps1` creates `.env` with a random `SECRET_KEY` and an administrator account `admin@anatova.local`; the generated password is in `.env` (`ADMIN_PASSWORD`). Using your own PostgreSQL: set `DATABASE_URL` in `.env` and run `setup.ps1 -SkipPostgres`.

Demo accounts (development only, created by `-Demo`): `free@`, `pro@`, `premium@anatova.local`, password `Demo-Passw0rd!2026`. **Never run `--demo` in production** (the seeder refuses when `ENVIRONMENT=production`).

Without any AI key everything except generation still works: chat, search and research degrade to an **extractive summary built only from retrieved sources**, and flagged as such in the UI.

### Manual setup (any OS)

```bash
python -m venv backend/.venv && backend/.venv/bin/pip install -r backend/requirements-dev.txt   # Scripts\ on Windows
cp .env.example .env            # set SECRET_KEY (python -c "import secrets;print(secrets.token_urlsafe(48))"), ADMIN_*, DATABASE_URL
cd backend && ../backend/.venv/bin/python -m alembic upgrade head && python -m app.seed --demo
uvicorn app.main:app --port 8010          # API + built UI if frontend/dist exists
cd ../frontend && npm ci && npm run dev   # Vite dev server, proxies /api to :8010 (ANATOVA_BACKEND overrides)
```

## AI providers

`.env` -> `AI_FALLBACK_ORDER=xai,groq,gemini,anthropic,openai`. The router uses the first *configured* provider and falls through on failure.

| Provider | Key variable | Notes |
|---|---|---|
| xAI Grok | `XAI_API_KEY` (`xai-...`) | Intended primary. Strongest available `grok-N` model is discovered from `/v1/models`; mini/fast variants serve the cheap tier. |
| Groq | `GROQ_API_KEY` (`gsk_...`) | **A different company from xAI.** Open-weight models; by default `gpt-oss-120b` reasoning, `qwen3.8-27b` research, `gpt-oss-20b` fast. The free tier has tight per-minute token limits: the router falls back to a sibling model, then to the next provider. |
| Gemini / OpenAI / Anthropic | `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY` | Optional fallbacks (and embeddings for Gemini/OpenAI). |
| Ollama | `OLLAMA_BASE_URL` | Used for **embeddings only** (`nomic-embed-text`). Add `,ollama` to `AI_FALLBACK_ORDER` to also use it for text (CPU-only small models are slow: 1-4 minutes per answer). |

Leave model variables blank for auto-discovery, or pin them (`XAI_REASONING_MODEL`, ...). Keys are read from the environment only; they are never logged, stored, returned by the API or sent to the browser (the admin AI-health page shows *configured yes/no*). If a key was ever pasted somewhere shared, rotate it.

Check what is live: sign in as admin -> **Admin -> AI health** (providers, reachability, model routing per role, live per-role test), or `GET /api/admin/ai/health`.

## Plans and access

| | FREE | PRO | PREMIUM |
|---|---|---|---|
| AI tutor chat | 15 / day | 100 / day | 500 / day |
| Medical search, research, sources, question banks, exams, live PubMed/Europe PMC | - | yes (research 20/day) | yes (80/day) |
| Adaptive & AI-generated MCQs, clinical cases, OSCE + AI patient, flashcards, study plan, progress, voice, personalization | - | - | yes (60 AI generations/day) |

Enforcement is server-side (entitlements + daily quotas); the UI merely mirrors it. Administrators can grant per-user entitlements and plans.

Paid plans are bought through the configured processor (`PAYMENT_PROVIDER=stripe|paddle`). The browser is only redirected to hosted checkout; **the plan changes when a verified webhook arrives**, never because the browser says so. The Stripe and Paddle integrations are **IMPLEMENTED - NOT LIVE TESTED against the real sandboxes** (they are exercised by signed-payload tests against a mock transport; see [docs/PAYMENTS.md](docs/PAYMENTS.md) for the credentials and the sandbox checklist). `PAYMENTS_MODE=simulated` (development only, refused in production) records a plan change for demos; `disabled` turns purchasing off.

## Testing

```powershell
.\scripts\test.ps1              # backend hermetic (no network; 618 tests) + frontend unit tests (33) + type-check/build
.\scripts\test.ps1 -Live        # + real-API tests (provider keys in .env; PubMed, Europe PMC)
.\scripts\test.ps1 -E2E         # + Playwright browser tests against the running stack
.\scripts\test.ps1 -Eval        # + AI evaluation harness (writes backend\eval\reports)
```

For e2e, start the stack with a higher auth rate limit (20 auth calls/min/IP by default would throttle a fast test run): `$env:RATE_LIMIT_AUTH_PER_MIN=400`, then `$env:E2E_CHANNEL="msedge"` (or run `npx playwright install chromium`) and optionally `E2E_ADMIN_EMAIL` / `E2E_ADMIN_PASSWORD` for the admin check. See [docs/TESTING.md](docs/TESTING.md).

## Documentation

* [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) - components, RAG and research pipeline, provider router, security model, data model
* [docs/API.md](docs/API.md) - all 153 endpoints (generated)
* [docs/TESTING.md](docs/TESTING.md) - test layers, evaluation methodology and measured results
* [docs/OPERATIONS.md](docs/OPERATIONS.md) - configuration reference, production notes, backup, troubleshooting
* [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) - $0-first deployment (Cloud Run scale-to-zero + Neon Free + Groq free tier), costs, migrations, what is and is not verified
* [docs/PAYMENTS.md](docs/PAYMENTS.md) - Stripe/Paddle setup, webhook security, subscription lifecycle, sandbox checklist
* [docs/MEDICAL_SOURCES.md](docs/MEDICAL_SOURCES.md) - multilingual source policy, authority tiers, ranking, provenance

## Known limitations

* The bundled knowledge base is a small set of **educational summaries** (clearly labelled "ANATOVA educational"), not clinical guidelines. Authoritative answers come from live PubMed / Europe PMC retrieval and from documents an administrator uploads (PDF, DOCX, TXT, MD, HTML).
* Vector search runs in-process (numpy) over embeddings stored in PostgreSQL; `pgvector` is not required. Fine to tens of thousands of chunks; use a dedicated vector store beyond that (`VECTOR_DATABASE_URL` already separates the database).
* Stripe/Paddle sandbox calls, Tavily/Brave web search, the Docker image build, the CI workflow and any cloud deployment have **not been executed** (no credentials, Docker or cloud project in the development environment) - see the status tables in docs/PAYMENTS.md and docs/DEPLOYMENT.md.
* No email delivery (no password-reset e-mail flow - administrators can revoke sessions and reset via the database).
* Rate limiting is per process; behind several instances use Cloud Armor or a shared limiter for hard limits.
* No direct connectors for AWMF, RKI, BfArM, Minzdrav, eLIBRARY etc. (no public APIs): those sources are recognised, classified and ranked when they appear via web search or admin import, but are not crawled.
* Seed content for cases/OSCE/questions is largely English; the UI and AI answers are localised.
* xAI Grok support is implemented and unit-tested against the documented API shape, but was not exercised against the live xAI service in development (no `xai-` key was available); Groq was validated live.
