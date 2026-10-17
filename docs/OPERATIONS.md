# Operations

## Configuration reference

All settings are environment variables (or `.env` at the repository root). `.env.example` lists every one with comments; `.env` is git-ignored and excluded from the release archive. Highlights:

| Variable | Default | Meaning |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` disables `/docs`, enables `Secure` cookies + HSTS, refuses weak/missing secrets and the demo seeder |
| `DATABASE_URL` | local portable PostgreSQL (port 5433) | any SQLAlchemy URL; PostgreSQL 14+ recommended |
| `VECTOR_DATABASE_URL` | empty | store embeddings in a separate database |
| `SECRET_KEY` | - (required) | JWT signing key, >= 32 random characters |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | - | first administrator, created at start-up if missing |
| `AI_PROVIDER`, `AI_FALLBACK_ORDER` | `auto`, `xai,groq,gemini,anthropic,openai` | provider selection and fallback |
| `*_API_KEY`, `*_MODEL` | empty | credentials; blank models are auto-discovered |
| `EMBEDDING_PROVIDER` | empty (auto) | `local` forces offline hashing embeddings |
| `SEARCH_PROVIDER` | `pubmed` | plus optional `tavily` / `brave` web search restricted to authoritative domains |
| `NCBI_API_KEY`, `NCBI_EMAIL` | empty | higher PubMed rate limit; recommended by NCBI |
| `RATE_LIMIT_*_PER_MIN` | 20 / 30 / 240 | auth / AI / default, per client address, per process |
| `TRUSTED_PROXY_COUNT` | `0` | proxies you control in front of the app (Cloud Run: 1); verify with `GET /api/admin/diagnostics/request` |
| `MANUAL_BILLING_TELEGRAM_URL` / `_WHATSAPP_URL` / `_EMAIL`, `MANUAL_PRICE_PRO` / `_PREMIUM` | empty | where students contact you to subscribe (at least one required in production) and display-only prices (docs/PAYMENTS.md) |
| `PAYMENTS_MODE` | `simulated` | `simulated` (development only: switch plans without paying) or `disabled` |
| `MULTILINGUAL_EXPANSION` | `auto` | `off` / `auto` / `always`: add translated query variants for retrieval (docs/MEDICAL_SOURCES.md) |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_STATEMENT_TIMEOUT_MS` | 10, 20, 30000 | instances x (pool+overflow) must stay below PostgreSQL `max_connections` |
| `GROQ_TPM_LIMIT` | `8000` | tokens per minute and model that Groq's **free tier** allows (the prompt plus the requested answer count). The app keeps a one-minute ledger per model: it cuts the answer size to fit, sends a call that cannot fit to a sibling model, waits up to 10 s when every model is momentarily full, and only then falls back to a source summary. `0` switches it off (paid tier) |
| `TURNSTILE_SITE_KEY`, `TURNSTILE_SECRET_KEY` | empty | Cloudflare Turnstile (free CAPTCHA): with both set, sign-up and password-reset requests need a solved challenge (checked server-side; refused if Cloudflare cannot be reached). The CSP opens for `challenges.cloudflare.com` only then. Create the widget at dash.cloudflare.com > Turnstile (hostname = your site) |
| `MAX_FAILED_LOGINS`, `LOCKOUT_MINUTES` | 8, 10 | failed sign-ins for one address **from one client** before that pair is refused for the lock time (429 with `Retry-After`); a stranger cannot lock the real owner out |
| `LOGIN_ATTEMPTS_PER_IP`, `LOGIN_ATTEMPTS_PER_EMAIL` | 10 per 15 min, 60 per hour | failed attempts from one client across all addresses (stops trying many e-mails), and for one address from all clients (slows a distributed guess); a successful sign-in gives its attempt back |
| `CHAT_LIVE_SEARCH_DEADLINE_SECONDS` | 3.0 | in the tutor chat a slow literature service is left out after this long and the answer starts from stored sources; search and research modes wait for the full deadline |
| `HOLD_UNREVIEWED_SOURCES` | true | a teaching summary marked `medical_review_required` is not retrieved for answers until a physician approves it (`python -m app.seed.approve_topic`); see `docs/REVIEW.md` |
| `LLM_MAX_OUTPUT_TOKENS` | 3000 | longest model answer; one cut by this limit is marked as incomplete |
| `REFRESH_TOKEN_IN_BODY` | `false` | the refresh token lives only in the HttpOnly cookie; `true` also returns it in the JSON for API clients that cannot keep cookies |
| `DRUG_NAME_CHECK` | `true` | a question about a medicine whose name no drug card and no RxNorm entry knows is answered with "could not find it", not with an invented mechanism (`research/drug_check.py`) |
| `BCRYPT_ROUNDS` | `12` | cost of a password hash, 10-15. 12 is about 0.35 s of one CPU core per sign-in or sign-up (`scripts/load_test.py`); on a very small host 11 halves it. Existing hashes keep working |
| `LOG_FORMAT`, `METRICS_TOKEN` | `text`, empty | `json` for Cloud Logging; `/api/metrics` needs the bearer token (disabled when empty) |
| `STORE_UPLOADED_FILES` | `true` | `false` on stateless hosts; text and embeddings stay in the database |
| `COOKIE_DOMAIN`, `REFRESH_COOKIE_SAMESITE`, `ALLOWED_HOSTS`, `MAX_REQUEST_BYTES` | empty, `lax`, empty, 2 MB | split-domain cookies, Host allow-list, JSON body limit |

## Production checklist

1. `ENVIRONMENT=production`, a strong `SECRET_KEY` (>= 32 chars), a real `ADMIN_PASSWORD`, `ALLOW_REGISTRATION` as desired, `CORS_ORIGINS`/`FRONTEND_URL`/`BACKEND_URL` set to your public https origins. The application refuses to start otherwise and lists the problems (`core/config.production_problems`).
2. Managed PostgreSQL; run `python -m alembic upgrade head` (the app does not create tables in production); then `python -m app.seed` (without `--demo`).
3. Serve behind an HTTPS reverse proxy (cookies are `Secure` in production). Set `TRUSTED_PROXY_COUNT` to the number of proxies in front of the app and confirm with `GET /api/admin/diagnostics/request`; with the default `0` every client is seen as the proxy's address.
4. `npm run build`; the backend serves `frontend/dist` itself, or serve it from the proxy and route `/api` to uvicorn. Run uvicorn with several workers (`--workers N`); rate-limit buckets are per process, so put a shared limiter at the proxy for multi-worker deployments.
5. Put provider keys in the secret store of your platform, not in files. Rotate any key that was ever shared in chat or a ticket.
6. Payments: follow the sandbox checklist in docs/PAYMENTS.md and only then switch the provider to live keys; `PAYMENTS_MODE=simulated` is refused in production.
7. Containers, Cloud Run, Neon, costs: docs/DEPLOYMENT.md (the deployment is designed to cost $0 until you have revenue).

## Database

* Schema is managed by Alembic (`backend/alembic`, revisions `0001`-`0005`). `alembic check` reports no drift from the models; up/down/up was verified on PostgreSQL 16. Apply migrations from a one-off job before rolling out a new version; `/api/health/ready` answers 503 while the schema is behind this build.
* Portable local PostgreSQL: `.\scripts\db.ps1 init|start|stop|status|psql` (data in `.data\pg`, port 5433, database/user `anatova`).
* Production backups: managed automated backups + point-in-time recovery (docs/DEPLOYMENT.md); rehearse a restore. Local backup: `pg_dump` (`.tools\pgsql\bin\pg_dump.exe -h 127.0.0.1 -p 5433 -U anatova anatova > backup.sql`). Uploaded originals are in `UPLOAD_DIR`; extracted text and embeddings are in the database.

## Knowledge base

* Admin -> **Knowledge & sources**: upload PDF/DOCX/TXT/MD/HTML with a source type and authority tier; documents are chunked, deduplicated and embedded. **Re-index** fills any missing embeddings (also runs in the background at start-up).
* Changing the embedding provider re-embeds lazily: vectors are stored per embedder id, so old and new vectors never mix.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Answers say "AI model unavailable - extractive summary" | no provider reachable: check Admin -> AI health; keys, quota (Groq free tier limits tokens per minute), network |
| Login returns 429 | auth rate limit (20/min/IP by default) - wait a minute, or raise `RATE_LIMIT_AUTH_PER_MIN` for test automation |
| Port 8000 / 5173 busy | another process owns it; the scripts use 8010 / 5174 (`-ApiPort`, `-WebPort`) |
| `pg_ctl` cannot start | check `.data\pg.log`; port 5433 taken -> set `ANATOVA_PG_PORT` and `DATABASE_URL` |
| Every user hits the rate limit together / audit IPs are the proxy's | `TRUSTED_PROXY_COUNT` too low |
| `unsafe configuration` at start-up in production | the production validator; the message lists the problems |
| Search takes minutes locally | CPU embeddings (`bge-m3` via Ollama) for new records; use a hosted `EMBEDDING_PROVIDER` |
| Europe PMC 503 | transient upstream error; retried automatically, results fall back to PubMed + local knowledge |
| Arabic/Cyrillic text garbled in source files after scripted edits | edit with UTF-8-aware tools; avoid PowerShell 5.1 `Get-Content`/`Set-Content` round-trips |

## The AI chat switch (`VITE_ENABLE_CHAT`)

**Update:** the chat can now also be turned on without a rebuild: Admin -> Settings -> Site -> "Show the AI chat (AI Tutor and conversations)". It is shown when either the build switch or that setting is on. The rest of this section describes the build switch.

The AI chat (the "AI Tutor" page, the conversation history and every shortcut to them) is shown only when the **web app was built** with `VITE_ENABLE_CHAT=true`; any other value, or none, hides it. It is a build-time switch of the front end (`frontend/src/features.ts`): nothing of the chat was removed, and the backend (`/api/chat`, `/api/conversations`, the prompts, the saved conversations) is untouched and keeps answering.
With the switch off: the menu entries, the dashboard shortcut, "Recent conversations", the chat row in the daily usage, "Ask the tutor" on the subjects page, the chat lines in the plan comparison and the chat sentences of the landing page are not shown; `/tutor`, `/tutor/:id` and `/conversations` redirect to the dashboard; the page that calls the chat API is never mounted, so the browser sends no chat request.
**Render:** the service builds the Docker image, which reads the variable at build time. Add `VITE_ENABLE_CHAT` = `true` in the service's Environment, then **Manual Deploy > Clear build cache & deploy** (a plain restart is not enough: the value is baked into the build). Remove the variable (or set anything else) and redeploy to hide the chat again. Locally: `VITE_ENABLE_CHAT=true npm run dev` or `... npm run build`. Browser tests: `E2E_CHAT=on` against a build made with the switch on.
Not hidden on purpose (they are not the chat): medical search and research, the clinical-case helper (`/case-attempts/{id}/tutor`), the OSCE patient, and the privacy texts that name conversations as stored data.

## The case of the day on Telegram (optional)

Off until all four settings exist: `TELEGRAM_BOT_TOKEN` (from @BotFather), `TELEGRAM_BOT_USERNAME` (without the @), `TELEGRAM_WEBHOOK_SECRET` and `TELEGRAM_CRON_SECRET` (two long random strings you make up; never reuse a password). Steps:
1. Make the bot with @BotFather and put the four values in the Render environment, then redeploy.
2. Sign in as administrator and call `POST /api/telegram/admin/set-webhook` once (it tells Telegram the address and the secret; the answer is `{"ok": true}`).
3. The daily push: Render free has no scheduler, so use an outside one (cron-job.org, GitHub Actions, UptimeRobot): `POST https://<your site>/api/telegram/cron/<TELEGRAM_CRON_SECRET>` once a day at the hour you want (UTC). It sends the case of the day to each linked chat that has not answered today (once a day per chat) and answers `{"sent": n, "skipped": m}`.
A learner links a chat on the Case of the day page (a one-time code, valid 15 minutes) and can pause (`/stop`) or unlink at any time; only the chat id is stored; nothing is sent to a chat the owner did not link. The webhook and the cron address answer 404 without the right secret.

## Other settings added with the growth features
Nothing new is needed for the growth dashboard (Admin > Growth), question reports and the editors' queue (Editor tools, role `editor`), the friend invitations (a week of PRO for both after 10 answers; the reward row has source `referral`) or the public glossary (`/glossary`, in the sitemap). New tables are created by migration `0015` at start-up.
