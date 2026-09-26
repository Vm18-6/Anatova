#!/usr/bin/env bash
# ANATOVA 2.0 -> Google Cloud, $0-first.
#
#   ONE Cloud Run service (API + built web app, same origin, scale to zero, at most 1 instance)
#   + Neon Free PostgreSQL (external; https://neon.com, no Cloud SQL)
#   + Secret Manager (6 secrets = the free allowance) + Artifact Registry + Cloud Build (free allowances)
#   + the free https://<service>-<project-number>.<region>.run.app address (no custom domain, no Firebase).
#
# NOT EXECUTED YET: nothing in this script has run against a Google Cloud project. Read docs/DEPLOYMENT.md first.
# Secret values are never put on a command line: they are read from environment variables and piped to Secret Manager.
#
# Order:  neon (check) -> project (once, dry run first) -> setup -> webhook -> secrets -> build -> migrate -> deploy -> verify        (or: all)
# Values come from the environment or from the git-ignored file .env.deploy (NEON_DATABASE_URL, STRIPE_SECRET_KEY, STRIPE_PRICE_PRO, STRIPE_PRICE_PREMIUM,
# GROQ_API_KEY, ADMIN_EMAIL, ADMIN_PASSWORD, optional NCBI_EMAIL, BILLING_ACCOUNT).
set -euo pipefail

# Optional git-ignored file (default .env.deploy) with NAME=value lines, so secrets never have to be typed or pasted. Only these names are read;
# nothing is evaluated by the shell. A non-empty value in the file WINS over an ambient environment variable of the same name (an unrelated
# variable from another project must never be deployed by accident); the names that differ are reported, never the values.
load_deploy_env() {
  local f="${DEPLOY_ENV_FILE:-.env.deploy}" line name val cr=$'\r'
  [ -f "$f" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%"$cr"}"
    case "$line" in ''|'#'*) continue;; esac
    name="${line%%=*}"; val="${line#*=}"
    if [[ "$val" == \"*\" || "$val" == \'*\' ]]; then val="${val:1:${#val}-2}"; fi   # strip one pair of surrounding quotes
    case "$name" in
      PROJECT|NEON_DATABASE_URL|STRIPE_SECRET_KEY|STRIPE_PRICE_PRO|STRIPE_PRICE_PREMIUM|GROQ_API_KEY|ADMIN_EMAIL|ADMIN_PASSWORD|NCBI_EMAIL|BILLING_ACCOUNT)
        [ -n "$val" ] || continue
        if [ -n "${!name:-}" ] && [ "${!name}" != "$val" ]; then echo "NOTE: $name is also set in your environment with a different value; the value in $f is used." >&2; fi
        export "$name=$val" ;;
    esac
  done < "$f"
}
load_deploy_env

# ------------------------------------------------------------------ configuration (override through the environment)
PROJECT="${PROJECT:-}"                          # required by every command that talks to Google Cloud; NOT by neon / neon-verify / migrate
REGION="${REGION:-us-central1}"                 # US region: the always-free egress / storage allowances only apply to North America
SERVICE="${SERVICE:-anatova}"
REPO="${REPO:-anatova}"
RUNTIME_SA_NAME="anatova-run"
# Cost guard rails. Deliberately not overridable: more instances or a warm instance would leave the free tier.
MIN_INSTANCES=0
MAX_INSTANCES=1
MEMORY="${MEMORY:-512Mi}"                       # measured: ~110 MB idle, ~135 MB after chats; raise to 1Gi if you ingest large PDFs
CONCURRENCY="${CONCURRENCY:-20}"
IMAGE="${IMAGE:-$REGION-docker.pkg.dev/$PROJECT/$REPO/anatova:$(git rev-parse --short HEAD 2>/dev/null || echo latest)}"
# Neon: connections per process = DB_POOL_SIZE + DB_MAX_OVERFLOW (one instance only)
DB_POOL_SIZE="${DB_POOL_SIZE:-3}"; DB_MAX_OVERFLOW="${DB_MAX_OVERFLOW:-3}"
DB_POOL_RECYCLE_SECONDS=240                     # Neon suspends idle compute after 5 minutes; do not keep connections longer than that
export DB_CONNECT_TIMEOUT_SECONDS=30            # waking a suspended Neon compute took 3.6-7.6 s when measured; the app default (10 s) leaves no margin. Also used by the neon / migrate checks

# Exactly 6 secrets = Secret Manager's free allowance of active versions.  name inside Cloud Run -> secret id
declare -A SECRET_ID=(
  [DATABASE_URL]=anatova-database-url [SECRET_KEY]=anatova-secret-key [STRIPE_SECRET_KEY]=anatova-stripe-secret-key
  [STRIPE_WEBHOOK_SECRET]=anatova-stripe-webhook-secret [GROQ_API_KEY]=anatova-groq-api-key [ADMIN_PASSWORD]=anatova-admin-password
)
# Environment variable each value is read from (NEON_DATABASE_URL = the *direct* Neon connection string)
declare -A SECRET_SOURCE=(
  [DATABASE_URL]=NEON_DATABASE_URL [STRIPE_SECRET_KEY]=STRIPE_SECRET_KEY [GROQ_API_KEY]=GROQ_API_KEY [ADMIN_PASSWORD]=ADMIN_PASSWORD
)


need_project() { [ -n "$PROJECT" ] || { printf 'ERROR: set PROJECT to your Google Cloud project id
' >&2; exit 1; }; }
say() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
secret_exists() { gcloud secrets describe "$1" --project "$PROJECT" >/dev/null 2>&1; }
project_number() { gcloud projects describe "$PROJECT" --format='value(projectNumber)'; }
app_url() { echo "${APP_URL:-https://$SERVICE-$(project_number).$REGION.run.app}"; }   # deterministic Cloud Run URL, needed at first boot

put_secret() {  # put_secret SECRET_ID VALUE  (value is piped, never printed); older versions are destroyed
  local id="$1" value="$2" latest v
  if secret_exists "$id"; then printf '%s' "$value" | gcloud secrets versions add "$id" --project "$PROJECT" --data-file=- >/dev/null
  else printf '%s' "$value" | gcloud secrets create "$id" --project "$PROJECT" --replication-policy=automatic --data-file=- >/dev/null; fi
  # exactly one active version per secret, otherwise the free allowance of 6 active versions is exceeded
  # tr -d '\r': on Windows gcloud.cmd ends its lines with CRLF, which would corrupt the version id
  latest="$(gcloud secrets versions list "$id" --project "$PROJECT" --filter='state=enabled' --sort-by='~createTime' --limit=1 --format='value(name.basename())' | tr -d '\r')"
  for v in $(gcloud secrets versions list "$id" --project "$PROJECT" --filter='state=enabled' --format='value(name.basename())' | tr -d '\r'); do
    [ "$v" = "$latest" ] || gcloud secrets versions destroy "$v" --secret "$id" --project "$PROJECT" --quiet >/dev/null
  done
}

neon_direct_check() {  # migrations and the startup statement timeout need Neon's *direct* endpoint, not the "-pooler" host
  local url="${NEON_DATABASE_URL:?export NEON_DATABASE_URL (Neon dashboard > Connect > untick 'Connection pooling' > copy the string)}"
  case "$url" in *-pooler.*) die "NEON_DATABASE_URL is a pooled (-pooler) connection string; use the direct one (migrations and the statement timeout need session state).";; esac
  case "$url" in postgresql://*|postgres://*|postgresql+psycopg://*) ;; *) die "NEON_DATABASE_URL does not look like a PostgreSQL connection string";; esac
}

backend_python() {  # absolute path of the backend virtualenv's python (or a system python)
  local p; for p in backend/.venv/Scripts/python.exe backend/.venv/bin/python; do [ -x "$p" ] && { echo "$(pwd)/$p"; return; }; done
  command -v python3 || command -v python
}

# ------------------------------------------------------------------ commands
cmd_project() {
  say "Dedicated Google Cloud project '$PROJECT' (DRY RUN unless CONFIRM_CREATE_PROJECT=yes)"
  : "${BILLING_ACCOUNT:?export BILLING_ACCOUNT (gcloud billing accounts list) or put it in .env.deploy}"
  echo "Would run:"
  echo "  1. gcloud projects create $PROJECT --name \"${PROJECT_NAME:-ANATOVA 2}\"                    (free; a project by itself costs nothing)"
  echo "  2. gcloud billing projects link $PROJECT --billing-account <your billing account>      (free by itself; it is what allows paid services)"
  echo "Nothing else: no API is enabled and no resource is created by this command."
  [ "${CONFIRM_CREATE_PROJECT:-}" = "yes" ] || { echo "Dry run only. Re-run with CONFIRM_CREATE_PROJECT=yes to create the project."; return 0; }
  gcloud projects create "$PROJECT" --name "${PROJECT_NAME:-ANATOVA 2}"
  gcloud billing projects link "$PROJECT" --billing-account "$BILLING_ACCOUNT"
}

cmd_setup() {
  say "Enabling APIs (all have free allowances; none is billed by itself)"
  gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com iam.googleapis.com cloudresourcemanager.googleapis.com --project "$PROJECT"
  say "Artifact Registry repository"
  gcloud artifacts repositories describe "$REPO" --location "$REGION" --project "$PROJECT" >/dev/null 2>&1 || \
    gcloud artifacts repositories create "$REPO" --repository-format=docker --location "$REGION" --project "$PROJECT"
  say "Runtime service account (may only read this project's secrets; there is no database role: the database is Neon)"
  local sa="$RUNTIME_SA_NAME@$PROJECT.iam.gserviceaccount.com"
  gcloud iam service-accounts describe "$sa" --project "$PROJECT" >/dev/null 2>&1 || gcloud iam service-accounts create "$RUNTIME_SA_NAME" --display-name "ANATOVA Cloud Run" --project "$PROJECT"
  gcloud projects add-iam-policy-binding "$PROJECT" --member "serviceAccount:$sa" --role roles/secretmanager.secretAccessor --condition=None >/dev/null
  echo "The public URL of the service will be: $(app_url)"
}

cmd_webhook() {
  say "Stripe TEST-mode webhook endpoint for $(app_url)/api/billing/webhook/stripe (its signing secret goes straight into Secret Manager)"
  : "${STRIPE_SECRET_KEY:?export STRIPE_SECRET_KEY (a sk_test_ key)}"
  local py secret; py="$(backend_python)"
  secret="$("$py" deploy/stripe_webhook.py create --url "$(app_url)/api/billing/webhook/stripe")"
  [ -n "$secret" ] || die "no signing secret was returned"
  put_secret "${SECRET_ID[STRIPE_WEBHOOK_SECRET]}" "$secret"
  secret=""
  echo "Stored ${SECRET_ID[STRIPE_WEBHOOK_SECRET]} (value not shown)."
}

cmd_secrets() {
  say "Secret Manager: 6 secrets, values read from the environment, nothing echoed"
  neon_direct_check
  secret_exists "${SECRET_ID[SECRET_KEY]}" || put_secret "${SECRET_ID[SECRET_KEY]}" "$( (python3 -c 'import secrets; print(secrets.token_urlsafe(64))' 2>/dev/null) || python -c 'import secrets; print(secrets.token_urlsafe(64))')"
  local name src
  for name in "${!SECRET_SOURCE[@]}"; do
    src="${SECRET_SOURCE[$name]}"
    if [ -n "${!src:-}" ]; then put_secret "${SECRET_ID[$name]}" "${!src}"; echo "  stored ${SECRET_ID[$name]}"
    elif ! secret_exists "${SECRET_ID[$name]}"; then die "missing: export $src (needed for ${SECRET_ID[$name]})"; fi
  done
  if ! secret_exists "${SECRET_ID[STRIPE_WEBHOOK_SECRET]}"; then
    [ "${ALLOW_MISSING_WEBHOOK_SECRET:-}" = "yes" ] || die "missing ${SECRET_ID[STRIPE_WEBHOOK_SECRET]}: run '$0 webhook' first (or set ALLOW_MISSING_WEBHOOK_SECRET=yes to store the other five now)"
    echo "NOTE: ${SECRET_ID[STRIPE_WEBHOOK_SECRET]} does not exist yet; '$0 webhook' creates it, and 'deploy' refuses to run without it."
  fi
}

cmd_build() {
  say "Building $IMAGE with Cloud Build (same-origin web app: VITE_API_BASE_URL stays empty)"
  gcloud builds submit --project "$PROJECT" --machine-type e2-standard-2 --tag "$IMAGE" .   # the 2,500 free build-minutes are for e2-standard-2 in the default pool
}

cmd_neon() {
  say "Neon connection check (direct endpoint, TLS, statement timeout, cold connect, reconnect after all connections drop)"
  neon_direct_check
  "$(backend_python)" deploy/neon_check.py
}

cmd_migrate() {
  say "Schema migration + reference content, run FROM THIS MACHINE against Neon (no Cloud Run job, so nothing extra is billed)"
  neon_direct_check
  local py; py="$(backend_python)"
  "$py" deploy/neon_check.py
  ( cd backend
    export DATABASE_URL="$NEON_DATABASE_URL" ENVIRONMENT=development   # the environment beats .env; development: the runtime-only production settings are not needed here
    "$py" -m alembic upgrade head
    "$py" -m alembic check
    "$py" -m app.seed )
  "$py" deploy/neon_check.py --after-migration      # revision == head, all tables, no drift, seed present, reconnect works
  echo "Neon schema is at head, matches the models and is seeded."
}

cmd_neon_verify() {
  say "Verify the migrated Neon database (read-only)"
  neon_direct_check
  "$(backend_python)" deploy/neon_check.py --after-migration
}

cmd_deploy() {
  local url; url="$(app_url)"
  [ -n "${STRIPE_PRICE_PRO:-}" ] && [ -n "${STRIPE_PRICE_PREMIUM:-}" ] || die "export STRIPE_PRICE_PRO and STRIPE_PRICE_PREMIUM (Stripe TEST price ids)"
  [ -n "${ADMIN_EMAIL:-}" ] || die "export ADMIN_EMAIL (first administrator)"
  local id; for id in "${SECRET_ID[@]}"; do secret_exists "$id" || die "secret $id does not exist: run '$0 webhook' (Stripe webhook secret) and '$0 secrets' first"; done
  say "Deploying $SERVICE: min-instances=$MIN_INSTANCES max-instances=$MAX_INSTANCES, CPU throttled outside requests, $MEMORY, $REGION"
  local sa="$RUNTIME_SA_NAME@$PROJECT.iam.gserviceaccount.com" secrets="" name
  for name in "${!SECRET_ID[@]}"; do secrets="$secrets${secrets:+,}$name=${SECRET_ID[$name]}:latest"; done
  local env="ENVIRONMENT=production;LOG_FORMAT=json;LOG_LEVEL=INFO;STORE_UPLOADED_FILES=false;AUTO_CREATE_TABLES=false"
  env="$env;FRONTEND_URL=$url;BACKEND_URL=$url;CORS_ORIGINS=$url;TRUSTED_PROXY_COUNT=1"
  env="$env;DB_POOL_SIZE=$DB_POOL_SIZE;DB_MAX_OVERFLOW=$DB_MAX_OVERFLOW;DB_POOL_RECYCLE_SECONDS=$DB_POOL_RECYCLE_SECONDS;DB_CONNECT_TIMEOUT_SECONDS=$DB_CONNECT_TIMEOUT_SECONDS"
  env="$env;OLLAMA_BASE_URL=;EMBEDDING_PROVIDER=local;AI_FALLBACK_ORDER=groq;SEARCH_PROVIDER=pubmed;NCBI_EMAIL=${NCBI_EMAIL:-}"
  env="$env;PAYMENTS_MODE=disabled;PAYMENT_PROVIDER=stripe;STRIPE_PRICE_PRO=$STRIPE_PRICE_PRO;STRIPE_PRICE_PREMIUM=$STRIPE_PRICE_PREMIUM;ADMIN_EMAIL=$ADMIN_EMAIL"
  gcloud run deploy "$SERVICE" --image "$IMAGE" --region "$REGION" --project "$PROJECT" --service-account "$sa" --allow-unauthenticated \
    --port 8080 --cpu 1 --memory "$MEMORY" --cpu-throttling --min-instances "$MIN_INSTANCES" --max-instances "$MAX_INSTANCES" --concurrency "$CONCURRENCY" --timeout 300 \
    --set-secrets "$secrets" --set-env-vars "^;^$env"
  local actual; actual="$(gcloud run services describe "$SERVICE" --region "$REGION" --project "$PROJECT" --format='value(status.url)')"
  echo "Service URL: $actual"
  [ "$actual" = "$url" ] || die "the service URL differs from the one configured at boot ($url). Re-run: APP_URL=$actual $0 deploy   (and recreate the Stripe webhook for that URL)"
}

cmd_budget() {
  say "Budget alerts (email only: Google budgets do NOT stop spending). Needs BILLING_ACCOUNT (see: gcloud billing accounts list)"
  : "${BILLING_ACCOUNT:?export BILLING_ACCOUNT=XXXXXX-XXXXXX-XXXXXX}"
  gcloud services enable billingbudgets.googleapis.com --project "$PROJECT"
  gcloud billing budgets create --billing-account "$BILLING_ACCOUNT" --display-name "anatova-guard" --budget-amount 1USD \
    --filter-projects "projects/$PROJECT" --threshold-rule percent=0.5 --threshold-rule percent=1.0 --threshold-rule percent=5.0
}

cmd_verify() {
  local url; url="$(app_url)"
  say "Smoke test of $url (the first request after idle wakes the container and Neon: allow up to a minute)"
  curl -fsS --max-time 90 "$url/api/health/ready" && echo
  curl -fsS --max-time 30 -o /dev/null -w "web app HTTP %{http_code}\n" "$url/"
  curl -fsSI --max-time 30 "$url/" | grep -iE "content-security-policy|strict-transport-security" || true
  curl -sS --max-time 30 -o /dev/null -w "webhook without a signature (expect 400) HTTP %{http_code}\n" -X POST -d '{}' "$url/api/billing/webhook/stripe"
}

case "${1:-}" in
  neon|neon-verify|migrate) ;;                  # database-only: no Google Cloud involved
  project|setup|webhook|secrets|build|deploy|budget|verify|all) need_project ;;
esac
case "${1:-}" in
  project) cmd_project ;; setup) cmd_setup ;; webhook) cmd_webhook ;; secrets) cmd_secrets ;; build) cmd_build ;; neon) cmd_neon ;; neon-verify) cmd_neon_verify ;; migrate) cmd_migrate ;; deploy) cmd_deploy ;; budget) cmd_budget ;; verify) cmd_verify ;;
  all) cmd_setup; cmd_webhook; cmd_secrets; cmd_build; cmd_migrate; cmd_deploy; cmd_verify ;;
  *) echo "usage: PROJECT=<id> $0 {project|setup|neon|neon-verify|webhook|secrets|build|migrate|deploy|budget|verify|all}"; exit 2 ;;
esac
