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
| `RATE_LIMIT_*_PER_MIN` | 20 / 30 / 240 | auth / AI / default, per IP |
| `PAYMENTS_MODE` | `simulated` | `disabled` turns plan switching off |

## Production checklist

1. `ENVIRONMENT=production`, a strong `SECRET_KEY`, a real `ADMIN_PASSWORD`, `ALLOW_REGISTRATION` as desired, `CORS_ORIGINS` set to your origin.
2. Managed PostgreSQL; run `python -m alembic upgrade head` (the app does not create tables in production); then `python -m app.seed` (without `--demo`).
3. Serve behind an HTTPS reverse proxy (cookies are `Secure` in production). If the proxy sits in front, ensure it forwards the client IP so per-IP rate limits are meaningful.
4. `npm run build`; the backend serves `frontend/dist` itself, or serve it from the proxy and route `/api` to uvicorn. Run uvicorn with several workers (`--workers N`); rate-limit buckets are per process, so put a shared limiter at the proxy for multi-worker deployments.
5. Put provider keys in the secret store of your platform, not in files. Rotate any key that was ever shared in chat or a ticket.
6. Payments: integrate a real processor before charging anyone; `PAYMENTS_MODE=simulated` is for demonstrations only.

## Database

* Schema is managed by Alembic (`backend/alembic`, initial revision `0001`). `alembic check` reports no drift from the models.
* Portable local PostgreSQL: `.\scripts\db.ps1 init|start|stop|status|psql` (data in `.data\pg`, port 5433, database/user `anatova`).
* Backup: `pg_dump` (`.tools\pgsql\bin\pg_dump.exe -h 127.0.0.1 -p 5433 -U anatova anatova > backup.sql`). Uploaded originals are in `UPLOAD_DIR`; extracted text and embeddings are in the database.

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
| Europe PMC 503 | transient upstream error; retried automatically, results fall back to PubMed + local knowledge |
| Arabic/Cyrillic text garbled in source files after scripted edits | edit with UTF-8-aware tools; avoid PowerShell 5.1 `Get-Content`/`Set-Content` round-trips |
