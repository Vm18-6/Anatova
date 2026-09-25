#!/usr/bin/env bash
# ANATOVA 2.0 -> Google Cloud: Cloud Run (API) + Cloud SQL for PostgreSQL + Secret Manager + Firebase Hosting (static frontend / CDN).
#
# NOT EXECUTED during development: no Google Cloud project, credentials, Docker or gcloud were available. Read it, run it step by step
# (`./deploy/gcp.sh setup`, `secrets`, `build`, `migrate`, `deploy`, `domain`, `frontend`) and verify each result. See docs/DEPLOYMENT.md.
#
# Requirements: gcloud (authenticated, project selected), Docker or Cloud Build, Node 22 + firebase-tools for the frontend.
set -euo pipefail

# ------------------------------------------------------------------ configuration (override through the environment)
PROJECT="${PROJECT:?set PROJECT to your Google Cloud project id}"
REGION="${REGION:-europe-west1}"
DOMAIN="${DOMAIN:-anatova.com}"                 # public domain; the app is served from https://$DOMAIN and the API from https://api.$DOMAIN
API_HOST="${API_HOST:-api.$DOMAIN}"
APP_URL="${APP_URL:-https://$DOMAIN}"
SERVICE="${SERVICE:-anatova-api}"
JOB="${JOB:-anatova-migrate}"
REPO="${REPO:-anatova}"
SQL_INSTANCE="${SQL_INSTANCE:-anatova-pg}"
SQL_TIER="${SQL_TIER:-db-custom-1-3840}"        # 1 vCPU / 3.75 GB; raise for production load
DB_NAME="${DB_NAME:-anatova}"
DB_USER="${DB_USER:-anatova_app}"
IMAGE="${IMAGE:-$REGION-docker.pkg.dev/$PROJECT/$REPO/anatova:$(git rev-parse --short HEAD 2>/dev/null || echo latest)}"
SQL_CONN="$PROJECT:$REGION:$SQL_INSTANCE"
MAX_INSTANCES="${MAX_INSTANCES:-5}"
# connections per instance = DB_POOL_SIZE + DB_MAX_OVERFLOW; MAX_INSTANCES x that must stay below the Cloud SQL max_connections
DB_POOL_SIZE="${DB_POOL_SIZE:-4}"; DB_MAX_OVERFLOW="${DB_MAX_OVERFLOW:-4}"
AI_SECRETS=(XAI_API_KEY GROQ_API_KEY GEMINI_API_KEY OPENAI_API_KEY ANTHROPIC_API_KEY TAVILY_API_KEY BRAVE_API_KEY NCBI_API_KEY OPENALEX_API_KEY
            STRIPE_SECRET_KEY STRIPE_WEBHOOK_SECRET PADDLE_API_KEY PADDLE_WEBHOOK_SECRET ADMIN_PASSWORD METRICS_TOKEN)

say() { printf '\n==> %s\n' "$*"; }
secret_exists() { gcloud secrets describe "$1" --project "$PROJECT" >/dev/null 2>&1; }
put_secret() {  # put_secret NAME VALUE  (value is piped, never printed or put on a command line)
  if secret_exists "$1"; then printf '%s' "$2" | gcloud secrets versions add "$1" --project "$PROJECT" --data-file=- >/dev/null
  else printf '%s' "$2" | gcloud secrets create "$1" --project "$PROJECT" --replication-policy=automatic --data-file=- >/dev/null; fi
}

cmd_setup() {
  say "Enabling APIs"
  gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com --project "$PROJECT"
  say "Artifact Registry repository"
  gcloud artifacts repositories describe "$REPO" --location "$REGION" --project "$PROJECT" >/dev/null 2>&1 || \
    gcloud artifacts repositories create "$REPO" --repository-format=docker --location "$REGION" --project "$PROJECT"
  say "Cloud SQL (PostgreSQL 16, private backups + point-in-time recovery)"
  if ! gcloud sql instances describe "$SQL_INSTANCE" --project "$PROJECT" >/dev/null 2>&1; then
    gcloud sql instances create "$SQL_INSTANCE" --database-version=POSTGRES_16 --tier "$SQL_TIER" --region "$REGION" --project "$PROJECT" \
      --storage-auto-increase --backup-start-time=03:00 --enable-point-in-time-recovery --retained-backups-count=14 --availability-type=zonal \
      --database-flags=log_min_duration_statement=1000
  fi
  gcloud sql databases describe "$DB_NAME" --instance "$SQL_INSTANCE" --project "$PROJECT" >/dev/null 2>&1 || gcloud sql databases create "$DB_NAME" --instance "$SQL_INSTANCE" --project "$PROJECT"
  if ! secret_exists anatova-database-url; then
    local pw; pw="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
    gcloud sql users create "$DB_USER" --instance "$SQL_INSTANCE" --password "$pw" --project "$PROJECT" >/dev/null
    put_secret anatova-database-url "postgresql+psycopg://$DB_USER:$pw@/$DB_NAME?host=/cloudsql/$SQL_CONN"
    echo "Created database user and the anatova-database-url secret."
  fi
  say "Runtime service account"
  local sa="anatova-run@$PROJECT.iam.gserviceaccount.com"
  gcloud iam service-accounts describe "$sa" --project "$PROJECT" >/dev/null 2>&1 || gcloud iam service-accounts create anatova-run --display-name "ANATOVA Cloud Run" --project "$PROJECT"
  for role in roles/cloudsql.client roles/secretmanager.secretAccessor; do
    gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$sa" --role "$role" --condition=None >/dev/null
  done
}

cmd_secrets() {
  say "Secret Manager (values are read from the environment; nothing is echoed)"
  secret_exists anatova-secret-key || put_secret anatova-secret-key "$(python3 -c 'import secrets; print(secrets.token_urlsafe(64))')"
  for name in "${AI_SECRETS[@]}"; do
    if [ -n "${!name:-}" ]; then put_secret "anatova-$(echo "$name" | tr '[:upper:]_' '[:lower:]-')" "${!name}"; echo "  stored $name"; fi
  done
  echo "Set any missing key later with:  printf '%s' \"\$VALUE\" | gcloud secrets versions add anatova-<name> --data-file=-"
}

cmd_build() {
  say "Building $IMAGE with Cloud Build (the SPA is baked for a same-origin deployment; use the 'frontend' command for the CDN)"
  gcloud builds submit --project "$PROJECT" --tag "$IMAGE" .
}

cmd_migrate() {
  say "Cloud Run job: alembic upgrade head + reference content (run BEFORE every deploy that changes the schema)"
  local sa="anatova-run@$PROJECT.iam.gserviceaccount.com"
  local verb=create; gcloud run jobs describe "$JOB" --region "$REGION" --project "$PROJECT" >/dev/null 2>&1 && verb=update
  gcloud run jobs "$verb" "$JOB" --image "$IMAGE" --region "$REGION" --project "$PROJECT" --service-account "$sa" \
    --set-cloudsql-instances "$SQL_CONN" --set-secrets "DATABASE_URL=anatova-database-url:latest,SECRET_KEY=anatova-secret-key:latest" \
    --set-env-vars "^;^ENVIRONMENT=production;FRONTEND_URL=$APP_URL;BACKEND_URL=https://$API_HOST;CORS_ORIGINS=$APP_URL,https://www.$DOMAIN" \
    --command sh --args "-c,alembic upgrade head && python -m app.seed" --max-retries 0 --task-timeout 600
  gcloud run jobs execute "$JOB" --region "$REGION" --project "$PROJECT" --wait
}

cmd_deploy() {
  say "Deploying $SERVICE"
  local sa="anatova-run@$PROJECT.iam.gserviceaccount.com" secrets="DATABASE_URL=anatova-database-url:latest,SECRET_KEY=anatova-secret-key:latest"
  for name in "${AI_SECRETS[@]}"; do
    secret_exists "anatova-$(echo "$name" | tr '[:upper:]_' '[:lower:]-')" && secrets="$secrets,$name=anatova-$(echo "$name" | tr '[:upper:]_' '[:lower:]-'):latest"
  done
  local env="ENVIRONMENT=production;LOG_FORMAT=json;LOG_LEVEL=INFO;STORE_UPLOADED_FILES=false;AUTO_CREATE_TABLES=false"
  env="$env;FRONTEND_URL=$APP_URL;BACKEND_URL=https://$API_HOST;CORS_ORIGINS=$APP_URL,https://www.$DOMAIN"
  env="$env;TRUSTED_PROXY_COUNT=${TRUSTED_PROXY_COUNT:-1};DB_POOL_SIZE=$DB_POOL_SIZE;DB_MAX_OVERFLOW=$DB_MAX_OVERFLOW"
  env="$env;OLLAMA_BASE_URL=;PAYMENTS_MODE=disabled;PAYMENT_PROVIDER=${PAYMENT_PROVIDER:-}"
  env="$env;STRIPE_PRICE_PRO=${STRIPE_PRICE_PRO:-};STRIPE_PRICE_PREMIUM=${STRIPE_PRICE_PREMIUM:-};PADDLE_PRICE_PRO=${PADDLE_PRICE_PRO:-};PADDLE_PRICE_PREMIUM=${PADDLE_PRICE_PREMIUM:-}"
  env="$env;PADDLE_ENVIRONMENT=${PADDLE_ENVIRONMENT:-sandbox};EMBEDDING_PROVIDER=${EMBEDDING_PROVIDER:-gemini}"
  env="$env;ADMIN_EMAIL=${ADMIN_EMAIL:-};SEARCH_PROVIDER=${SEARCH_PROVIDER:-pubmed};NCBI_EMAIL=${NCBI_EMAIL:-}"
  # --no-cpu-throttling: background embedding/indexing threads keep running between requests. --min-instances 1: no cold start for chat.
  gcloud run deploy "$SERVICE" --image "$IMAGE" --region "$REGION" --project "$PROJECT" --service-account "$sa" --allow-unauthenticated \
    --port 8080 --cpu 1 --memory 2Gi --cpu-boost --no-cpu-throttling --min-instances 1 --max-instances "$MAX_INSTANCES" --concurrency 40 --timeout 300 \
    --add-cloudsql-instances "$SQL_CONN" --set-secrets "$secrets" --set-env-vars "^;^$env"
  gcloud run services describe "$SERVICE" --region "$REGION" --project "$PROJECT" --format='value(status.url)'
}

cmd_domain() {
  say "Custom domain for the API (then add the DNS records printed below at your DNS provider; HTTPS certificates are automatic)"
  gcloud beta run domain-mappings create --service "$SERVICE" --domain "$API_HOST" --region "$REGION" --project "$PROJECT" || true
  gcloud beta run domain-mappings describe --domain "$API_HOST" --region "$REGION" --project "$PROJECT" --format='yaml(status.resourceRecords)'
}

cmd_frontend() {
  say "Building the SPA for the API at https://$API_HOST and deploying it to Firebase Hosting (CDN, automatic HTTPS)"
  ( cd frontend && npm ci --no-audit --no-fund && VITE_API_BASE_URL="https://$API_HOST" npm run build && npx firebase-tools deploy --only hosting --project "$PROJECT" )
}

cmd_verify() {
  say "Smoke test"
  curl -fsS "https://$API_HOST/api/health/ready" && echo
  curl -fsS -o /dev/null -w "frontend HTTP %{http_code}\n" "$APP_URL/"
  curl -fsSI "$APP_URL/" | grep -i "content-security-policy\|strict-transport-security" || true
}

case "${1:-}" in
  setup) cmd_setup ;; secrets) cmd_secrets ;; build) cmd_build ;; migrate) cmd_migrate ;; deploy) cmd_deploy ;; domain) cmd_domain ;; frontend) cmd_frontend ;; verify) cmd_verify ;;
  all) cmd_setup; cmd_secrets; cmd_build; cmd_migrate; cmd_deploy; cmd_domain ;;
  *) echo "usage: PROJECT=<id> $0 {setup|secrets|build|migrate|deploy|domain|frontend|verify|all}"; exit 2 ;;
esac
