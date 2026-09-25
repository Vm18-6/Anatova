# Deployment

Target: **Google Cloud Run** (API container) + **Cloud SQL for PostgreSQL** + **Secret Manager** + **Firebase Hosting** (static SPA behind a CDN), served from a configurable domain (`anatova.com` by default).

> **Status: IMPLEMENTED — NOT BUILT, NOT DEPLOYED.** The development machine had no Docker daemon, no `gcloud` and no Google Cloud project. Nothing in this file has been executed against a cloud. What *was* verified locally is listed under [What has and has not been verified](#what-has-and-has-not-been-verified). Do not describe a production deployment as done until you have run the [post-deploy checks](#post-deploy-checks) and they pass.

## 1. Topologies

| | **Split (recommended)** | **Single container** |
|---|---|---|
| App | `https://anatova.com` (Firebase Hosting, CDN) | `https://anatova.com` (the API container serves the built SPA) |
| API | `https://api.anatova.com` (Cloud Run) | same origin |
| Cookies | refresh cookie on `.anatova.com`, `SameSite=lax` (same *site*, so no `none` needed) | host-only cookie |
| CORS | `CORS_ORIGINS=https://anatova.com,https://www.anatova.com` | not needed |
| Frontend build | `VITE_API_BASE_URL=https://api.anatova.com npm run build` | default (`/api`) |
| Static asset caching | CDN edge | served by the app (`Cache-Control` set) |

`deploy/gcp.sh` implements the split topology. The `Dockerfile` also builds and bundles the SPA, so the single-container topology works by deploying only the Cloud Run service and mapping `anatova.com` to it.

Cookie/CORS settings for the split topology (all in `.env.example`): `COOKIE_DOMAIN=.anatova.com`, `REFRESH_COOKIE_SAMESITE=lax`, `CORS_ORIGINS=...`, `FRONTEND_URL=https://anatova.com`, `BACKEND_URL=https://api.anatova.com`, `ALLOWED_HOSTS=api.anatova.com`. Use `REFRESH_COOKIE_SAMESITE=none` only if the frontend lives on a different *site* (different registrable domain).

## 2. Prerequisites

* A Google Cloud project with billing enabled, `gcloud` authenticated (`gcloud auth login`, `gcloud config set project ...`).
* Node 22 and `firebase-tools` for the frontend (`firebase login`, `firebase init hosting` once with `dist` as the public directory — `frontend/firebase.json` is already provided).
* Ownership of the domain (DNS control).
* Keys for the providers you want live (see §7). None are required to *boot*; without an AI key chat degrades to extractive, source-only answers.

## 3. Deploy, step by step

```bash
export PROJECT=my-gcp-project REGION=europe-west1 DOMAIN=anatova.com
./deploy/gcp.sh setup      # APIs, Artifact Registry, Cloud SQL (PG16, PITR backups), DB user, runtime service account
./deploy/gcp.sh secrets    # SECRET_KEY (generated) + any provider keys present in your environment -> Secret Manager
./deploy/gcp.sh build      # Cloud Build -> Artifact Registry image
./deploy/gcp.sh migrate    # Cloud Run Job: alembic upgrade head + reference-content seed
./deploy/gcp.sh deploy     # Cloud Run service
./deploy/gcp.sh domain     # maps api.$DOMAIN; prints the DNS records to create
./deploy/gcp.sh frontend   # builds the SPA for api.$DOMAIN and deploys it to Firebase Hosting
./deploy/gcp.sh verify     # smoke test
```

Provider keys are read from your shell environment when you run `secrets` (for example `XAI_API_KEY=... STRIPE_SECRET_KEY=... ./deploy/gcp.sh secrets`) and are piped to Secret Manager — never written to disk, the image, the command line or the logs. Rotate a key by adding a new secret version and redeploying.

The Cloud Run service runs with: `--no-cpu-throttling` (background embedding/indexing threads keep running between requests), `--min-instances 1` (no cold start on chat), `--cpu-boost`, `--concurrency 40`, `--timeout 300` (long research answers), a dedicated service account with only `cloudsql.client` and `secretmanager.secretAccessor`, and `--add-cloudsql-instances` (Unix-socket connection; no public database IP required).

Environment set by the script: `ENVIRONMENT=production`, `LOG_FORMAT=json`, `STORE_UPLOADED_FILES=false` (Cloud Run's disk is ephemeral — extracted text and embeddings live in PostgreSQL), `OLLAMA_BASE_URL=` (empty disables Ollama; there is no Ollama in the cloud), `EMBEDDING_PROVIDER=local` by default (offline hashing embeddings: works without any embedding key, lower retrieval quality; set `gemini` or `openai` when you decide on hosted embeddings, and re-index — local `bge-m3` on a CPU is far too slow for production), `TRUSTED_PROXY_COUNT=1`, `PAYMENTS_MODE=disabled` until you deliberately enable a provider.

### DNS

`./deploy/gcp.sh domain` prints the records for `api.anatova.com` (a `CNAME` to `ghs.googlehosted.com.` for subdomains). Firebase Hosting shows the `A`/`TXT` records for `anatova.com` in its console. HTTPS certificates are issued automatically; allow up to an hour.

## 4. Migrations

Schema changes are applied by the migration job, **before** the new revision receives traffic, never by the web instances:

1. `./deploy/gcp.sh build`
2. `./deploy/gcp.sh migrate` (fails the deploy if a migration fails; `--max-retries 0`)
3. `./deploy/gcp.sh deploy`

Migrations are written to be backward compatible with the previous release (add columns/tables/indexes first, remove later) so a rolling deploy never sees a schema it cannot read. The chain (`0001`–`0005`) was verified locally on PostgreSQL 16: `upgrade head` → `alembic check` (models == schema) → `downgrade base` → `upgrade head`. `AUTO_CREATE_TABLES` must stay `false` in production (the start-up validator refuses otherwise).

## 5. Database, pooling and backups

* Cloud SQL PostgreSQL 16, automated daily backups (14 retained) and **point-in-time recovery** are enabled by `setup`. Restore = `gcloud sql backups restore` or a PITR clone (`gcloud sql instances clone --point-in-time ...`) followed by pointing `anatova-database-url` at the clone. **Run a restore drill before launch** — an untested backup is not a backup.
* **Connection budget:** `MAX_INSTANCES × (DB_POOL_SIZE + DB_MAX_OVERFLOW)` plus the migration job must stay below the instance's `max_connections`. Defaults in the script: 5 × (4 + 4) = 40 connections. `db-custom-1-3840` allows a few hundred; raise the tier before raising these numbers, or put PgBouncer/Cloud SQL managed connection pooling in front.
* Every query has a `statement_timeout` (`DB_STATEMENT_TIMEOUT_MS`, default 30 s) so a bad query cannot hold a connection forever; pool pre-ping and recycle are on.
* Enable Cloud SQL **deletion protection** and, for production, `--availability-type=regional` (high availability) — the script defaults to `zonal` to keep the first deployment cheap.

## 6. Security posture in the cloud

The application refuses to start with `ENVIRONMENT=production` and any of: a missing or shorter-than-32-character `SECRET_KEY`; a `DATABASE_URL` with the development credentials or SQLite; `CORS_ORIGINS`/`FRONTEND_URL` that are not public `https://` URLs (or contain localhost); `BACKEND_URL` not `https`; `RATE_LIMIT_ENABLED=false`; `AUTO_CREATE_TABLES=true`; a weak `ADMIN_PASSWORD`; `PAYMENT_PROVIDER=stripe` without its API key, webhook secret and both price ids (or a misspelled provider name); a Paddle selection without its webhook secret; an invalid `REFRESH_COOKIE_SAMESITE`/`PADDLE_ENVIRONMENT`. All problems except the `SECRET_KEY` check are reported together in one message. `/api/metrics` is simply disabled while `METRICS_TOKEN` is empty.

* **Client IP / rate limits:** Cloud Run puts exactly one Google front end in front of the container, hence `TRUSTED_PROXY_COUNT=1`. If you add a load balancer (Cloud Armor / external HTTPS LB) the count becomes 2. **Verify, do not assume:** sign in as admin and call `GET /api/admin/diagnostics/request` — `resolved_client_ip` must be *your* public address. If it shows a Google address, the count is too low; if it changes when you send your own `X-Forwarded-For`, it is too high.
* **Rate limiting is per process** (in-memory sliding window). With several instances the effective limit is `limit × instances`. For hard guarantees add Cloud Armor rate-based rules on the load balancer or a shared limiter (Redis/Memorystore). This is a known limit, not a hidden one.
* **Webhooks:** `https://api.anatova.com/api/billing/webhook/<provider>` must be reachable without authentication (it is authenticated by signature). Do not put it behind IAP or a login proxy. See `docs/PAYMENTS.md`.
* **Uploads:** `STORE_UPLOADED_FILES=false`; originals are not persisted. If you need originals, mount a Cloud Storage bucket — not implemented.
* **Outbound SSRF protection** pins resolved IPs; it is disabled automatically when an egress proxy (`HTTP_PROXY`/`HTTPS_PROXY`) is configured, because the proxy then resolves names. Prefer Cloud NAT over an HTTP proxy.
* **Headers:** the API sends CSP, HSTS, `X-Content-Type-Options`, `Frame-Options`, `Referrer-Policy`; `frontend/firebase.json` sends the equivalent set for the CDN, with `connect-src` limited to `https://api.anatova.com`. Change that origin in `firebase.json` if you use another domain.
* Secrets only in Secret Manager. `.env` is git-ignored and docker-ignored. CI uses throw-away values that appear nowhere else.

## 7. Provider configuration

| Capability | Variables | Notes |
|---|---|---|
| Text generation | `XAI_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `AI_FALLBACK_ORDER` | The router falls through the order on failure. Only Groq has been exercised with real requests. |
| Embeddings | `EMBEDDING_PROVIDER` = `gemini` \| `openai` \| `ollama` \| `local` | Changing the provider/model requires re-indexing (`POST /api/admin/knowledge/reindex`). Vectors of different models are never compared. |
| Web search | `SEARCH_PROVIDER`, `TAVILY_API_KEY`, `BRAVE_API_KEY` | PubMed/Europe PMC/OpenAlex/WHO IRIS need no key; set `NCBI_EMAIL`/`NCBI_API_KEY`/`OPENALEX_API_KEY` (OpenAlex rate-limits keyless traffic hard). |
| Payments | `PAYMENT_PROVIDER` = `stripe` \| `paddle`, `PAYMENTS_MODE`, keys and price ids | See `docs/PAYMENTS.md`. Stay in sandbox until an end-to-end sandbox run has passed. |

## 8. Local production-like stack (Docker Compose)

```bash
export SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
docker compose --env-file .env up --build      # http://localhost:8010
```

Starts PostgreSQL 16, runs migrations + seed once, then the API (which serves the SPA). It forces `ENVIRONMENT=development` because the image defaults to `production`, which correctly rejects `http://localhost` URLs. For evaluation only.

## 9. CI

`.github/workflows/ci.yml`: backend tests (hermetic, SQLite) → migrations up/down/up + `alembic check` on a PostgreSQL service → seed → `pip-audit`; frontend type-check + build + unit tests + `npm audit`; then the image job builds the image, boots the Compose stack, probes `/api/health/ready` and the SPA, and asserts that an unsafe production config is refused. **The workflow has never run** (no GitHub remote was available); its YAML and shell steps were only syntax-checked.

## Post-deploy checks

```bash
curl -fsS https://api.anatova.com/api/health/ready                       # {"status":"ready","database":"postgresql"}
curl -fsSI https://anatova.com/ | grep -i -e content-security-policy -e strict-transport-security
curl -fsS https://api.anatova.com/api/auth/me -o /dev/null -w "%{http_code}\n"   # 401 (no token)
```

Then, in a browser: register → confirm the refresh cookie is `Secure; HttpOnly` with domain `.anatova.com` → ask a question → check a citation opens its source → admin: `GET /api/admin/diagnostics/request` (client IP) → admin: `/api/admin/ai/health`. Payments: run the sandbox checklist in `docs/PAYMENTS.md` before enabling.

## Monitoring and operations

* Logs are JSON on stdout with a `severity` field, request id and no secrets → Cloud Logging picks them up natively. Create log-based metrics/alerts for `severity>=ERROR`, `webhook` failures, and HTTP 5xx.
* `GET /api/health/live` (process) and `/api/health/ready` (database) for uptime checks; `GET /api/metrics` (Prometheus text, bearer `METRICS_TOKEN`) for scraping.
* Alert on: 5xx rate, p95 latency, Cloud SQL CPU/connections/disk, unprocessed `PaymentEvent` rows (`status != processed`), AI provider breaker-open events.
* Roll back with `gcloud run services update-traffic anatova-api --to-revisions=<previous>=100`. Database rollbacks are forward-fixes; keep migrations backward compatible.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Container exits at start with `unsafe configuration` | The production validator; read the listed problems. |
| `503` on `/api/health/ready` | Cloud SQL instance not attached (`--add-cloudsql-instances`), wrong `DATABASE_URL` socket path, or the service account lacks `cloudsql.client`. |
| Every user shares one rate limit / audit rows show Google IPs | `TRUSTED_PROXY_COUNT` too low — use the diagnostics endpoint. |
| Login works but the session is lost on reload (split topology) | `COOKIE_DOMAIN`/`SameSite`/`CORS_ORIGINS` mismatch, or the SPA was built without `VITE_API_BASE_URL`. |
| Webhook `400`/`401` | Wrong signing secret for that endpoint, body modified by a proxy, or clock skew beyond the tolerance. |
| Slow first upload/answer after deploy | Hosted embedding key missing → falling back to `local` hashing (works, lower quality). |

## What has and has not been verified

| Item | Status |
|---|---|
| Migrations up/down/up + `alembic check` on PostgreSQL 16 (local) | **Verified** |
| Backend (hermetic + PostgreSQL) and frontend test suites, production frontend build | **Verified** |
| Production start-up validator, SSRF, headers, proxy handling (unit/API tests) | **Verified** |
| `deploy/gcp.sh` (`bash -n`), `firebase.json` (JSON), `docker-compose.yml` and `ci.yml` (YAML), Dockerfile stage references | Syntax-checked only |
| Docker image build, Compose run, CI run | **NOT RUN** — needs Docker / a GitHub remote |
| Cloud SQL, Cloud Run, Secret Manager, domain mapping, Firebase Hosting, TLS, Cloud Armor | **NOT DEPLOYED** — needs a Google Cloud project and DNS control |
| Stripe / Paddle sandbox calls, xAI, Tavily/Brave | **NOT LIVE TESTED** — need the respective credentials |
