# ANATOVA 2.0 - Architecture

```
React SPA ──HTTP/SSE──► FastAPI ──► services ──► PostgreSQL (SQLAlchemy 2, Alembic)
                          │            │
                          │            ├─► rag/        chunking, hybrid retrieval (BM25 + vectors), rerank
                          │            ├─► research/   PubMed + Europe PMC clients, source ranking, citation validation, conflicts
                          │            └─► ai/         provider router ─► xAI | Groq | Gemini | OpenAI | Anthropic | Ollama(embeddings)
                          ├─► payments/   Stripe | Paddle  <-- signed webhooks --> subscriptions --> entitlements
                          └─ core/     settings, JWT/bcrypt, rate limiting, SSRF-safe fetch, dependency guards
```

## Backend layout (`backend/app`)

| Package | Responsibility |
|---|---|
| `api/` | HTTP routers: `auth`, `profile` (profile, subjects, subscription, dashboards), `chat`, `research` (search + research + history), `sources`, `provenance`, `billing` (checkout, portal, webhooks), `ops` (health, readiness, metrics), `mcq`, `cases`, `osce`, `flashcards`, `studyplan`, `drugs`, `admin` |
| `payments/` | `PaymentProvider` abstraction (`base`), `stripe_provider`, `paddle_provider` (httpx only, signature verification), `service` (webhook -> normalised event -> idempotent state machine -> entitlements) |
| `services/` | Business logic: chat orchestration, entitlements and quotas, question generation and validation, case engine, OSCE engine, SM-2 (`srs`), study-plan generator, progress analytics, personalization |
| `ai/` | `providers.py` (HTTP clients, redaction), `router.py` (discovery, tiers, fallback, circuit breakers, cost-aware role selection), `prompts.py`, `safety.py`, `embeddings.py`, `cache.py` |
| `rag/` | `textproc` (PDF/DOCX/HTML/TXT extraction, sanitising), `multilingual` (Arabic/Russian/German stemming, compound splitting, language detection), `ingest` (chunk, dedupe, embed), `index` (in-process vector + BM25 snapshot), `retrieval` (language-aware hybrid search, RRF, rerank, context assembly) |
| `research/` | `literature` + `connectors` (PubMed, Europe PMC, OpenAlex, WHO IRIS), `source_registry` (domain rules: tier, kind, country, language), `source_ranking` (7-factor rank), `multilingual` (query planning/expansion), `citations`, `engine` (the research pipeline), `openfda`, `repo` |
| `core/` | settings + production validator, JWT/bcrypt, rate limiting, SSRF-safe fetch with IP pinning, `netutil` (trusted-proxy client IP), `observability` (request ids, JSON logs, metrics) |
| `db/` | SQLAlchemy models (41 tables), sessions/pooling. Migrations `0001`-`0005` in `backend/alembic` |
| `seed/` | Reference content: 20 educational documents, 11 subjects with topics, 4 exam definitions, ~56 questions, 4 cases, 5 OSCE stations, 12 drug records (no dosing) |

## AI provider layer

* Every provider implements `list_models`, `generate`, `stream`, `embed` over plain `httpx` (no vendor SDKs) and is registered in `ai/router.py`.
* **Model discovery.** Model ids are never hard-coded as the only option: each provider's model list is fetched and classified into three roles - `reasoning` (hard questions, grading), `research` (search summaries, evidence synthesis), `fast` (classification, query rewriting, OSCE patient). Grok is ranked by generation number and mini/fast suffix; Groq by parameter count; Gemini by pro/flash/flash-lite. Explicit `*_MODEL` variables always win.
* **Cost-aware routing.** `select_role` maps a request to a tier: FREE never receives the strongest tier; casual questions use `fast`; clinical-vignette or multi-step reasoning prompts and research use the stronger tiers.
* **Fallback.** Order comes from `AI_FALLBACK_ORDER`. A 429 opens a short breaker on that *model* (the router tries a sibling model of the same provider first); 401/403/5xx/timeouts open a breaker on the *provider*; 400/404 mark a model unusable. When nothing is available the caller receives `AIUnavailable` and chat/research return an **extractive answer assembled only from retrieved passages**, flagged `degraded`.
* **Secrets.** `redact()` and a `RedactingFilter` on every log handler strip key-shaped strings from log records and from `ProviderError` messages, so keys cannot reach logs, exceptions, audit metadata or API responses. Health endpoints expose only booleans.
* **Cache.** Two-level (in-process LRU + database) cache for deterministic, non-personal results only: opt-in LLM completions (keyed by role, prompt and sources), query embeddings (24 h) and PubMed / Europe PMC searches (6 h). Purge from the admin API.
* Chain-of-thought (`<think>...`) blocks are stripped from model output, including while streaming.

## Retrieval and the research pipeline

Retrieval never depends on an LLM decision. For every non-chit-chat message:

1. **Analyse** - a heuristic planner (keywords, language, follow-up detection) always decides `needs = true`; an LLM planner may only *widen* the query (translation to English, expansion), and is used only for non-English, follow-up, search and research requests.
2. **Local retrieval** - BM25 + vector search fused by Reciprocal Rank Fusion over the knowledge base (embeddings: Gemini/OpenAI/Ollama, default local model `bge-m3` which is cross-language, or a 512-d hashing fallback when none is available), heuristic rerank (authority, evidence level, recency, title match, language), optional LLM rerank. The original-language query is always searched first; an English planner variant and (optionally, `MULTILINGUAL_EXPANSION`) LLM-translated variants are added. Language never confers authority.
3. **Live literature** - PubMed (E-utilities), Europe PMC, OpenAlex and WHO IRIS, queried in parallel under a deadline (`LIVE_SEARCH_DEADLINE_SECONDS`); slow connectors are dropped, duplicates merged by PMID/DOI/URL/title+year. Chat is *local-first*: live search runs only if local evidence is insufficient (fewer than 3 passages with score >= 0.6 from >= 2 sources); Search and Research modes always go live. New records are ingested and embedded (in the background for chat).
4. **Rank and classify** - each source gets an authority tier (T1 regulator/government/guideline body ... T5 unverified) and kind from the source registry, an evidence label (guideline, systematic review, RCT, cohort, case report, textbook, educational, ...) and a 7-factor rank (authority, evidence, recency, relevance, language match, kind, publication quality) with caps for tier 4/5 sources. Every step is recorded so `GET /api/provenance` can show answer -> citation -> passage -> document -> source. Untrusted web domains are excluded unless `ALLOW_UNTRUSTED_WEB_SOURCES=true`.
5. **Conflict detection** - claims about the same topic that disagree across sources are surfaced as a comparison.
6. **Generate** with numbered context `[S1]..[Sn]`; the prompt requires a marker at the end of every factual sentence and forbids inventing identifiers.
7. **Validate citations** - markers that do not map to a retrieved source are removed; PMIDs, DOIs, URLs and author-year citations that were not in the retrieved set are stripped; variants (`【S3】`, `(S3)`, `[S 3]`) are canonicalised; citation coverage and weakly supported claims are reported. Nothing the model invents can reach the user as a reference.

The UI shows each source's tier, evidence label, date, the passages used, and whether it was actually cited.

## Learning modules

* **Questions** - `pending_review` -> `validated` -> `approved`. AI-generated questions are grounded in retrieved sources, structurally validated, then checked by a second model pass; learners see their own unapproved questions (labelled) until an editor approves them. Sessions: practice (immediate feedback), timed/exam (answers hidden until finish, server-enforced time limit), review mistakes, adaptive (weakness-weighted selection).
* **Clinical cases** - authored JSON with a hidden answer key. The API only ever returns what the learner has legitimately revealed; scoring is deterministic (keyword/synonym matching) across history, examination, investigations (penalising unnecessary tests), differential, diagnosis and management. The Socratic tutor is given only the revealed facts and is told not to disclose the answer.
* **OSCE** - stations with a checklist and a *fact-limited* AI patient: the deterministic engine decides which hidden facts a question touches; the model may only phrase those facts, and a leak check rejects replies that contain other facts. Marking combines checklist keywords, elicited topics and an optional strict AI examiner pass; critical misses cap the rating at Borderline.
* **Flashcards** - SM-2 scheduling (`services/srs.py`), AI card generation grounded in retrieved sources, bookmarks.
* **Study plan** - deterministic scheduler from exam date, weekday/weekend hours, subjects and weak areas (study, revision, practice, mock, rest days); adjustable; tasks feed progress.
* **Progress** - per-topic mastery, timeline (bucketed in the client's time zone), goals, recommendations derived from measured performance.
* **Drugs** - curated records without dosing plus on-demand import of the official FDA label (openFDA -> DailyMed). Dosing may only be stored with a `source_id`; the UI states that dosing is shown only from authoritative sources.

## Security model

* **Auth** - bcrypt password hashes, password-strength policy, JWT access tokens (30 min, in memory only in the browser; `iss`/`aud` validated; a per-user `token_version` makes deactivation, role change and "revoke sessions" take effect immediately), rotating refresh tokens stored hashed in the database and delivered as `httpOnly` cookies (`SameSite` configurable, `Secure` in production, optional `COOKIE_DOMAIN`); cookie-authenticated endpoints check `Origin` (CSRF). Reuse of a rotated token revokes the whole family. Login lock-out after repeated failures; constant-time comparison for unknown users; changing a password revokes all sessions. There are no development fallback secrets: production refuses to start without a strong `SECRET_KEY`.
* **Authorisation** - role (`student`/`editor`/`admin`) and plan entitlements are enforced in FastAPI dependencies, never only in the UI. Per-user data (conversations, attempts, cards, plans) is scoped by `user_id` on every query.
* **Rate limiting** - per-client sliding windows: auth 20/min, AI 30/min, default 240/min (configurable), per process. The client address comes from `X-Forwarded-For` only when `TRUSTED_PROXY_COUNT` says how many proxies you control (counted from the right, so a client cannot choose its own address). Daily plan quotas are enforced with an atomic conditional `UPDATE`, so concurrent requests cannot overshoot.
* **Input handling** - Pydantic validation everywhere; uploads are extension- and magic-byte-checked, size-limited and text-extracted; retrieved documents and user text are treated as **untrusted data** and passed through a prompt-injection sanitiser before entering prompts; the model is instructed to ignore instructions inside sources.
* **SSRF** - all server-side fetches of user-influenced URLs go through `core/ssrf.safe_fetch`: scheme allow-list, public-IP only (DNS resolved, re-checked after redirects and the connection pinned to the vetted address; pinning is skipped when an egress proxy is configured), size and time limits, authoritative-domain requirement.
* **Billing** - webhooks are authenticated by HMAC signature over the raw body with a timestamp tolerance (replay protection), deduplicated by a unique `(provider, event_id)` row, applied in a transaction, ordered by the provider's own timestamp (stale events ignored) and audited; failed events are kept for admin re-processing. The browser is never trusted to grant a plan.
* **Request hardening** - body-size limits (413), optional `Host` allow-list, request ids on every log line and response, JSON logs with secrets redacted, statement timeouts and pooled connections on PostgreSQL.
* **HTTP hardening** - CSP, `X-Frame-Options: DENY`, `nosniff`, Referrer/Permissions policy, HSTS in production, `Cache-Control: no-store` on the API, CORS allow-list. React escapes output; Markdown from models is rendered without raw HTML and with a `cite:`/`https:` link allow-list.
* **Audit log** - authentication, plan changes, admin actions, uploads. Secrets are redacted from log text.
* **Medical safety** - emergency phrases trigger an emergency notice; requests for personal treatment decisions get a scope reminder; answers are labelled educational; degraded (extractive) and unverified answers are clearly marked.

## Data model (41 tables)

Identity: `users`, `profiles`, `refresh_tokens`, `subscriptions`, `entitlements`, `usage_counters`, `audit_logs`.
Knowledge: `medical_sources`, `documents`, `document_chunks`, `chunk_vectors`, `citations`, `search_history`, `research_runs`, `cache_entries`.
Chat: `conversations`, `messages`, `feedback`, `bookmarks`.
Curriculum: `subjects`, `topics`, `exams`, `questions`, `question_exams`, `practice_sessions`, `question_attempts`.
Interactive: `clinical_cases`, `case_attempts`, `osce_stations`, `osce_attempts`, `flashcards`, `flashcard_reviews`.
Planning: `study_plans`, `study_plan_tasks`, `study_sessions`, `progress`, `goals`. Reference: `drugs`.
Billing: `payment_customers`, `payment_events` (webhook ledger: unique per provider event id), plus provider/period/status columns on `subscriptions`.

Timestamps are timezone-aware UTC on both PostgreSQL and SQLite (custom `UTCDateTime` type); JSON columns use JSONB on PostgreSQL.
