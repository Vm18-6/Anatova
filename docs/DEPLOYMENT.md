# Deployment ($0-first)

> **Status: IMPLEMENTED — NOT DEPLOYED.** Nothing here has run against a Google Cloud project, a Neon database or a container registry. What *was* verified locally is listed in [Verified and not verified](#verified-and-not-verified). Do not describe the application as deployed until the [post-deploy checks](#post-deploy-checks) pass on the public URL.

## Architecture

```
browser ──HTTPS──► Cloud Run  "anatova"  (one container: API + built web app, same origin)
                     min-instances 0 · max-instances 1 · CPU only while serving · 512 Mi · us-central1
                     │  ├─► Neon Free PostgreSQL 16 (external, direct endpoint, TLS)
                     │  ├─► Groq API (free tier)         AI answers
                     │  ├─► PubMed / Europe PMC / OpenAlex / WHO IRIS   (keyless literature search)
                     │  └─► Stripe (TEST mode)           checkout; webhooks arrive at  <url>/api/billing/webhook/stripe
                     └─ Secret Manager: 6 secrets      Artifact Registry + Cloud Build: image
```

| Concern | Choice | Why |
|---|---|---|
| Backend + frontend | **One Cloud Run service**, `https://anatova-<project-number>.us-central1.run.app` | Scale to zero, automatic HTTPS, same origin (no cookie or CORS problems), no custom domain, no separate frontend host |
| Database | **Neon Free** (0.5 GB, 100 CU-hours/month, suspends after 5 min idle) | Cloud SQL has no free tier |
| Embeddings | `EMBEDDING_PROVIDER=local` (in-process) | Ollama/bge-m3 cannot run on a free scale-to-zero host |
| Uploaded files | `STORE_UPLOADED_FILES=false` | Cloud Run's disk is ephemeral; text and vectors are stored in PostgreSQL |
| Background jobs | none | Nothing is scheduled; leftover embeddings are filled at the next start |
| Payments | Stripe **test** mode, webhook to the public URL | no live money |

Not used, on purpose: Cloud SQL, `--min-instances 1`, `--no-cpu-throttling`, Firebase Hosting, a custom domain, Cloud Run jobs, Cloud Storage. `deploy/gcp.sh` contains none of them and a test (`tests/test_deploy_scripts.py`) fails if one is added.

## What you do yourself (the assistant cannot create accounts or enter payment details)

1. **Neon** (no card asked for the Free plan): create an account and a project (region `AWS us-east-2` or `us-east-1`, close to `us-central1`). In *Connect* untick *Connection pooling* and copy the string. It is the **direct** endpoint: schema migrations and the statement timeout need session state, which Neon's pooler does not keep.
2. **Google Cloud**: a billing account (a payment method is required by Google even for the free tier) and a project; `gcloud auth login` (already done on this machine).
3. **Stripe**: test-mode products with two recurring monthly prices (PRO, PREMIUM).
4. **Groq**: an API key.
5. Put the values in the git-ignored file `.env.deploy` (template: `deploy/env.deploy.example`); never in chat, git or the image.

## Steps

```bash
export PROJECT=<your-project-id>             # REGION defaults to us-central1
./deploy/gcp.sh neon      # (no Google project needed) connection facts of your Neon database: direct endpoint, TLS, empty?, statement timeout, cold connect, reconnect
./deploy/gcp.sh setup     # enables the APIs, creates the Artifact Registry repository and the runtime service account
./deploy/gcp.sh webhook   # creates the Stripe TEST webhook endpoint for the predicted URL; its signing secret goes straight into Secret Manager
./deploy/gcp.sh secrets   # stores the 6 secrets
./deploy/gcp.sh build     # Cloud Build -> Artifact Registry
./deploy/gcp.sh migrate   # (no Google project needed) alembic upgrade head + check + seed FROM YOUR MACHINE against Neon, then verifies the result, BEFORE the app is public
./deploy/gcp.sh neon-verify   # read-only re-check of the migrated database: revision = head, all 41 tables, no drift, seed content, reconnect
./deploy/gcp.sh deploy    # Cloud Run: min 0, max 1
./deploy/gcp.sh verify    # smoke test of the public URL
./deploy/gcp.sh budget    # optional: budget e-mail alerts (BILLING_ACCOUNT)
```

The Cloud Run URL is deterministic (`https://<service>-<project-number>.<region>.run.app`), so it is known before the first start, which the production validator needs (`FRONTEND_URL`, `BACKEND_URL` and `CORS_ORIGINS` must be public https URLs). `deploy` stops with the exact command to run if Google ever assigns a different URL.

### Google APIs that will be enabled (by `setup`)
`run.googleapis.com`, `cloudbuild.googleapis.com`, `artifactregistry.googleapis.com`, `secretmanager.googleapis.com`, `iam.googleapis.com`, `cloudresourcemanager.googleapis.com`. Cloud Build additionally enables Cloud Storage and Cloud Logging implicitly (its source bucket holds a few MB). `budget` adds `billingbudgets.googleapis.com`.

### The 6 secrets (exactly Secret Manager's free allowance of active versions)
| Secret id | Source |
|---|---|
| `anatova-database-url` | `NEON_DATABASE_URL` |
| `anatova-secret-key` | generated (64 random characters) |
| `anatova-stripe-secret-key` | `STRIPE_SECRET_KEY` (`sk_test_...`) |
| `anatova-stripe-webhook-secret` | returned by `webhook` |
| `anatova-groq-api-key` | `GROQ_API_KEY` |
| `anatova-admin-password` | `ADMIN_PASSWORD` |

Older versions are destroyed after each update, otherwise a rotation would exceed the 6 free versions.

### Plain environment variables set on the service
`ENVIRONMENT=production`, `LOG_FORMAT=json`, `STORE_UPLOADED_FILES=false`, `AUTO_CREATE_TABLES=false`, `FRONTEND_URL` / `BACKEND_URL` / `CORS_ORIGINS` (the service URL), `TRUSTED_PROXY_COUNT=1`, `DB_POOL_SIZE=3`, `DB_MAX_OVERFLOW=3`, `DB_POOL_RECYCLE_SECONDS=240`, `OLLAMA_BASE_URL=` (empty), `EMBEDDING_PROVIDER=local`, `AI_FALLBACK_ORDER=groq`, `SEARCH_PROVIDER=pubmed`, `PAYMENTS_MODE=disabled`, `PAYMENT_PROVIDER=stripe`, `STRIPE_PRICE_PRO`, `STRIPE_PRICE_PREMIUM`, `ADMIN_EMAIL`, `NCBI_EMAIL`.

## Neon specifics (what the application does for it)

* A Neon URL starts with `postgresql://`; SQLAlchemy would then look for the psycopg2 driver, which is not installed. `app.core.config.normalize_database_url` rewrites `postgres://` / `postgresql://` to `postgresql+psycopg://` for `DATABASE_URL` and `VECTOR_DATABASE_URL`; `sslmode=require` and `channel_binding=require` pass through to libpq unchanged.
* On a **pooled** host (`-pooler`) the application does not send the `statement_timeout` startup option (PgBouncer transaction pooling keeps no session state). Use the direct endpoint to get the 30 s statement timeout; `gcp.sh` refuses a pooled URL for the migration and the secrets.
* Neon suspends an idle compute after 5 minutes. Pool pre-ping reconnects transparently (verified against a server that drops every connection), and connections are recycled after 240 s. The first request after a pause is slower: container start plus compute wake-up.
* Free-plan limits are hard: 0.5 GB storage (writes fail when full), 100 CU-hours/month (compute suspends until the next cycle), 5 GB egress. Nothing is billed; the site would stop working instead. Watch the Neon dashboard.

## Cost model

Free allowances used (Google, verified against the official documentation on 2026-09-26): Cloud Run 2 M requests, 180,000 vCPU-seconds and 360,000 GiB-seconds per month with request-based billing; Cloud Build 2,500 build-minutes; Artifact Registry 0.5 GB; Secret Manager 6 active versions and 10,000 access operations; 1 GB outbound from North America.

| Users (30% active daily, 4 chats + 0.3 research each) | Cloud Run | Neon | Groq | Total |
|---|---|---|---|---|
| 0 | $0 | $0 (suspended) | $0 | **$0** |
| 10 | $0 | $0 | $0 | **$0** |
| 50 | $0 | $0 | $0 (three free models share the load) | **$0** |
| 100 | $0 | $0 | free limit is about reached; paid overflow roughly $0–5 | **$0–5** |

These are estimates from stated assumptions, not measurements.

**Where a charge could still come from**
* **No hard cap on Google Cloud.** Budgets only send e-mails. The service is capped at one instance, which bounds the worst case, but a traffic flood on the public URL could still use paid request time. `gcp.sh budget` sets alerts at $0.50, $1 and $5.
* **Artifact Registry** over 0.5 GB (about $0.10 per extra GB-month): delete old images.
* **Cloud Build source bucket** and its logs: pennies at most.
* **Secret Manager** over 6 active versions: keep one version per secret (the script does).
* **Groq** is free with per-model limits (429 when exceeded, no billing); paid use needs a card.
* Egress outside North America is not free.

## Security posture (unchanged)

The production start-up validator still applies: strong `SECRET_KEY`, real database credentials (not the development defaults), https origins, admin password strength, Stripe key/webhook secret/both prices present and well-formed, no simulated billing, rate limiting on. The container runs as a non-root user; secrets come from Secret Manager; the service account may only read secrets.

* **Client IP and rate limits:** Cloud Run puts one Google front end in front of the container, hence `TRUSTED_PROXY_COUNT=1`. Sign in as admin and open `GET /api/admin/diagnostics/request`: `resolved_client_ip` must be your own public address.
* **Rate limiting is per process.** With `max-instances 1` that is exactly right.
* **Webhooks** are authenticated by signature; do not put the URL behind a login proxy.
* **CPU is throttled outside requests** (request-based billing, required for the free tier). Work that runs after a response may be paused or lost; the application re-indexes anything missing at the next start, so search results are only delayed, never wrong.

## Post-deploy checks

```bash
./deploy/gcp.sh verify
```
Then in a browser on the public URL: register → sign in → ask a question (an answer with numbered citations) → Subscription page shows "Test mode" → Upgrade opens `checkout.stripe.com` → pay with a Stripe **test** card → the webhook (Stripe dashboard > Developers > Webhooks > your endpoint) shows 200 and the plan becomes PRO. Then `GET /api/admin/diagnostics/request` as admin. Cold start (first request after idle) should complete within about a minute.

## Rollback, updates, cleanup

* Update: `./deploy/gcp.sh build && ./deploy/gcp.sh migrate && ./deploy/gcp.sh deploy` (migrations first; they are written to be backward compatible).
* Roll back traffic: `gcloud run services update-traffic anatova --to-revisions=<previous>=100 --region us-central1`.
* Remove everything: delete the Cloud Run service, the Artifact Registry repository and the secrets (or the whole project); delete the Neon project.

## Upgrading to a paid architecture later

When revenue justifies it: Cloud SQL (or a paid Neon plan) for the database with backups/PITR, `min-instances 1` and instance-based billing for warm starts and background work, a custom domain, hosted embeddings (`EMBEDDING_PROVIDER=gemini` or `openai`, then re-index) and Cloud Armor or a shared limiter when running more than one instance. None of that needs application changes beyond configuration.

## Local production-like stack (Docker Compose) and CI

`docker compose up --build` (see `docker-compose.yml`) starts PostgreSQL 16, migrates, and serves the app on http://localhost:8010 for evaluation. `.github/workflows/ci.yml` runs the tests, checks migrations on PostgreSQL and builds the image. **Neither has been run** (no Docker, no GitHub remote).

## Verified and not verified

| Item | Status |
|---|---|
| Migrations `0001`→`0005` from an empty database via the script's own `migrate` command (bare `postgresql://` URL): 41 tables, `alembic check` clean, seed loaded | **Verified** (local PostgreSQL 16, scratch schema) |
| `postgresql://` URL handling, direct vs pooled connection options, reconnect after every connection is dropped | **Verified** (unit tests and a real PostgreSQL) |
| Production start-up inside an image-like layout with a clean Python 3.13 environment: complete config boots, bad configs are refused | **Verified** |
| `deploy/gcp.sh` logic against a fake `gcloud`: 6 secrets, no secret value in any command, min 0 / max 1, no paid resources | **Verified** (fake `gcloud` only) |
| `deploy/stripe_webhook.py`: refuses live keys, no duplicates, never prints the key or secret | **Verified** (tests with a fake Stripe) |
| Neon itself: TLS, wake-up time, direct endpoint acceptance of the startup option | **NOT VERIFIED** — needs your Neon database (`./deploy/gcp.sh neon`) |
| Docker image build, Cloud Build, Cloud Run start, Secret Manager, HTTPS on `run.app`, the Stripe webhook against the public URL | **NOT DEPLOYED** |
