from __future__ import annotations

import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("anatova")


def normalize_database_url(url: str) -> str:
    """Managed PostgreSQL providers (Neon, Supabase, Heroku ...) hand out `postgres://` or `postgresql://` URLs. SQLAlchemy would then look
    for the psycopg2 driver, which is not installed, so name the psycopg 3 driver explicitly. URLs that already name a driver are unchanged."""
    u = url.strip()
    for prefix in ("postgresql://", "postgres://"):
        if u.startswith(prefix):
            return "postgresql+psycopg://" + u[len(prefix):]
    return u


ROOT_DIR = Path(__file__).resolve().parents[3]
BACKEND_DIR = ROOT_DIR / "backend"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(ROOT_DIR / ".env"), str(BACKEND_DIR / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- General ---
    ENVIRONMENT: str = "development"  # development | test | production
    APP_NAME: str = "ANATOVA 2.0"
    API_PREFIX: str = "/api"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"
    LOG_LEVEL: str = "INFO"
    FRONTEND_DIST_DIR: str = ""  # built SPA to serve (default: <repo>/frontend/dist); empty dir/missing = API only
    LOG_FORMAT: str = "text"  # text | json (one JSON object per line with a "severity" field: Cloud Logging / Datadog friendly)
    METRICS_TOKEN: str = ""  # bearer token required by GET /api/metrics; the endpoint is disabled while empty

    # --- Database ---
    DATABASE_URL: str = "postgresql+psycopg://anatova:anatova@localhost:5433/anatova"
    DB_POOL_SIZE: int = 10  # per process: instances x (pool + overflow) must stay below the database's max_connections
    DB_MAX_OVERFLOW: int = 20
    DB_POOL_RECYCLE_SECONDS: int = 1800
    DB_POOL_TIMEOUT_SECONDS: int = 30
    DB_CONNECT_TIMEOUT_SECONDS: int = 10
    DB_STATEMENT_TIMEOUT_MS: int = 30000  # PostgreSQL only; 0 disables
    VECTOR_DATABASE_URL: str = ""  # empty -> same database as DATABASE_URL
    AUTO_CREATE_TABLES: bool = False  # dev/test convenience; production uses Alembic
    AUTO_MIGRATE: bool = False  # run `alembic upgrade head` when the app starts (for hosts with no pre-deploy step, e.g. Render's free plan); always on when running on Render

    # --- Auth ---
    SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = 30
    REFRESH_TOKEN_DAYS: int = 14
    REFRESH_TOKEN_IN_BODY: bool = False  # the browser app lives on the HttpOnly cookie; a script-readable copy in the JSON is only for API clients that cannot keep cookies
    LOGIN_ATTEMPTS_PER_EMAIL: int = 60  # per hour for one address from any client: a slow distributed guess is still slowed (the lock a person hits is MAX_FAILED_LOGINS per address and client)
    LOGIN_ATTEMPTS_PER_IP: int = 10  # per 15 minutes for one client, whatever the addresses
    BCRYPT_ROUNDS: int = 12  # 10-15; cost of a password hash: ~0.35 s of one CPU core at 12; each step down halves it, 10 is the lowest sensible value. Only new hashes change
    MAX_FAILED_LOGINS: int = 8
    LOCKOUT_MINUTES: int = 10
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    ALLOW_REGISTRATION: bool = True
    PUBLIC_PREVIEW_ONLY: bool = False  # pause new accounts and purchases; preserve existing accounts and grants
    # Open beta: every new account starts with this plan for this many days (0 = new accounts start on FREE). After that the account returns to
    # FREE unless an administrator activates a plan. The daily quotas of the plan and GLOBAL_DAILY_LLM_CALLS still apply.
    NEW_USER_TRIAL_PLAN: str = "PREMIUM"
    NEW_USER_TRIAL_DAYS: int = 30
    # "Continue with Google": the OAuth client ID of a *Web application* client from Google Cloud Console (APIs & Services > Credentials).
    # Empty = Google sign-in is off and the button is hidden. It is public by design (it ships to the browser); there is no client secret here.
    TURNSTILE_SITE_KEY: str = ""  # Cloudflare Turnstile (free CAPTCHA); both keys set = sign-up, password sign-in and password-reset requests need a solved challenge
    TURNSTILE_SECRET_KEY: str = ""
    GOOGLE_CLIENT_ID: str = ""
    JWT_ISSUER: str = "anatova"
    JWT_AUDIENCE: str = "anatova-api"
    REFRESH_COOKIE_SAMESITE: str = "lax"  # lax | strict | none ("none" is only for a frontend on a different site; requires https)
    COOKIE_DOMAIN: str = ""  # e.g. .anatova.com when the app and the API are sibling subdomains
    # Number of reverse proxies / load balancers YOU control in front of the app. 0 = trust no forwarding header (safe default);
    # N = take the client address from X-Forwarded-For counting N entries from the right. Needed for correct rate limits and audit IPs.
    TRUSTED_PROXY_COUNT: int = 0
    ALLOWED_HOSTS: str = ""  # optional comma-separated Host header allow-list (e.g. api.anatova.com)
    MAX_REQUEST_BYTES: int = 2_000_000  # JSON request bodies; file uploads use MAX_UPLOAD_MB

    # --- Study-content translation (drugs, cases, OSCE, questions into ru / de / ar; see app/services/translate.py) ---
    CONTENT_TRANSLATION: bool = True  # serve stored translations when the web app asks for another language
    CONTENT_TRANSLATION_RUNTIME: bool = True  # also translate on first use when no stored translation exists (needs an AI provider)

    # --- E-mail (verification links) ---
    # EMAIL_PROVIDER: "" (off) | brevo | resend (both HTTPS APIs: free hosts such as Render's free plan block SMTP ports) | smtp
    EMAIL_PROVIDER: str = ""
    EMAIL_API_KEY: str = ""  # brevo / resend API key
    EMAIL_FROM: str = ""  # sender address; with Brevo it must be a verified sender, with Resend an address on a verified domain
    EMAIL_FROM_NAME: str = "ANATOVA"
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587  # 587 = STARTTLS, 465 = implicit TLS
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    EMAIL_VERIFY_HOURS: int = 48  # lifetime of a verification link
    # When true, a password account must confirm its e-mail address before it can use anything except the account screens
    # (administrators and accounts verified through Google are exempt). Requires working e-mail, otherwise nobody could sign up.
    REQUIRE_EMAIL_VERIFICATION: bool = False

    # --- Rate limiting (per client, sliding window) ---
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_AUTH_PER_MIN: int = 20
    RATE_LIMIT_AI_PER_MIN: int = 30
    RATE_LIMIT_DEFAULT_PER_MIN: int = 240

    # --- AI providers ---
    AI_PROVIDER: str = "auto"  # auto | xai | groq | gemini | openai | anthropic | ollama
    AI_FALLBACK_ORDER: str = "xai,groq,gemini,anthropic,openai"  # Ollama is not a text provider here (embeddings only); add it explicitly to opt in
    REASONING_PROVIDER: str = ""
    RESEARCH_PROVIDER: str = ""
    FAST_PROVIDER: str = ""
    EMBEDDING_PROVIDER: str = ""  # "" -> auto; "local" -> offline hashing embeddings
    # Across all users, how many AI calls one UTC day may make (0 = no cap). Past the cap, answers fall back to an extractive summary of the
    # retrieved sources instead of calling a provider, so a free-tier key or a paid budget cannot be burnt through by a burst of traffic.
    GLOBAL_DAILY_LLM_CALLS: int = 0
    CHAT_ENABLED: bool = False  # show the AI chat in the web app (changeable from the admin console: Admin > Settings)
    ANNOUNCEMENT_TEXT: str = ""  # a banner shown to everyone (Admin > Settings)
    ANNOUNCEMENT_TONE: str = "info"  # info | warn
    TELEGRAM_BOT_TOKEN: str = ""  # the case of the day on Telegram: token of the bot made with @BotFather; empty = the feature is off
    TELEGRAM_BOT_USERNAME: str = ""  # without the @
    TELEGRAM_WEBHOOK_SECRET: str = ""  # a long random string: the webhook address and the secret header Telegram sends both carry it
    TELEGRAM_CRON_SECRET: str = ""  # a long random string for the daily push, called by an outside scheduler (POST /api/telegram/cron/<secret>)
    SUPPORT_EMAIL: str = ""  # shown on the privacy and terms pages as the contact for data requests; empty = the pages do not name one

    XAI_API_KEY: str = ""
    XAI_BASE_URL: str = "https://api.x.ai/v1"
    XAI_MODEL: str = ""  # blank -> discovered from the account (strongest Grok); used for all roles unless overridden
    XAI_REASONING_MODEL: str = ""
    XAI_RESEARCH_MODEL: str = ""
    XAI_FAST_MODEL: str = ""

    GROQ_API_KEY: str = ""
    GROQ_BASE_URL: str = "https://api.groq.com/openai/v1"
    GROQ_MODEL: str = ""
    GROQ_REASONING_MODEL: str = ""
    GROQ_RESEARCH_MODEL: str = ""
    GROQ_FAST_MODEL: str = ""
    GROQ_TPM_LIMIT: int = 8000  # tokens per minute and model on the Groq free tier (prompt + requested answer); 0 switches the local budget off on a paid tier

    GEMINI_API_KEY: str = ""
    GEMINI_BASE_URL: str = "https://generativelanguage.googleapis.com/v1beta"
    GEMINI_REASONING_MODEL: str = ""  # blank -> discovered from account
    GEMINI_RESEARCH_MODEL: str = ""
    GEMINI_FAST_MODEL: str = ""
    GEMINI_EMBEDDING_MODEL: str = ""

    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_REASONING_MODEL: str = ""
    OPENAI_RESEARCH_MODEL: str = ""
    OPENAI_FAST_MODEL: str = ""
    OPENAI_EMBEDDING_MODEL: str = ""

    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_BASE_URL: str = "https://api.anthropic.com"
    ANTHROPIC_REASONING_MODEL: str = ""
    ANTHROPIC_RESEARCH_MODEL: str = ""
    ANTHROPIC_FAST_MODEL: str = ""

    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = ""  # blank -> best installed model; used for all roles unless overridden
    OLLAMA_REASONING_MODEL: str = ""
    OLLAMA_RESEARCH_MODEL: str = ""
    OLLAMA_FAST_MODEL: str = ""
    OLLAMA_EMBEDDING_MODEL: str = "bge-m3"  # multilingual (100+ languages); nomic-embed-text is English-centric

    LLM_TIMEOUT_SECONDS: float = 180.0
    LLM_MAX_OUTPUT_TOKENS: int = 3000  # a long answer (a management table) was cut off at 2048
    MODEL_DISCOVERY_TTL_SECONDS: int = 900
    CACHE_TTL_SECONDS: int = 3600

    # --- Search / research ---
    SEARCH_PROVIDER: str = "pubmed"  # pubmed | europepmc | tavily | brave | none (PubMed+EuropePMC always usable)
    DRUG_NAME_CHECK: bool = True  # a question about a medicine whose name no drug card and no RxNorm entry knows is not answered (research/drug_check.py)
    SEARCH_ENABLE_PUBMED: bool = True
    SEARCH_ENABLE_EUROPEPMC: bool = True
    SEARCH_ENABLE_OPENALEX: bool = True  # scholarly index incl. Russian/German/Arabic journals (keyless)
    SEARCH_ENABLE_WHO_IRIS: bool = True  # WHO publications, many available in Arabic and Russian (keyless)
    OPENALEX_API_KEY: str = ""  # OpenAlex meters usage in daily credits; a free key raises the quota (anonymous use allows ~100 searches/day)
    OPENALEX_EMAIL: str = ""  # optional contact address for OpenAlex's polite pool (falls back to NCBI_EMAIL)
    # Multilingual research. The original question is always searched in its own language. Expansion adds translated
    # queries in the other supported languages: off | auto (research mode only) | always (every live search).
    MULTILINGUAL_EXPANSION: str = "auto"
    MULTILINGUAL_LANGUAGES: str = "en,de,ru,ar"
    MULTILINGUAL_MAX_EXPANSIONS: int = 2
    TAVILY_API_KEY: str = ""
    BRAVE_API_KEY: str = ""
    OPENFDA_API_KEY: str = ""
    NCBI_API_KEY: str = ""
    NCBI_EMAIL: str = ""
    NCBI_TOOL: str = "anatova"
    SEARCH_TIMEOUT_SECONDS: float = 8.0
    SEARCH_MAX_RESULTS: int = 8
    LIVE_SEARCH_DEADLINE_SECONDS: float = 8.0
    HOLD_UNREVIEWED_SOURCES: bool = True  # a teaching summary marked `medical_review_required` is not retrieved for answers until a physician approves it (app.seed.approve_topic)
    CHAT_LIVE_SEARCH_DEADLINE_SECONDS: float = 3.0  # in the tutor chat a slow literature service is left out after this long: the answer starts from the stored sources (search and research modes wait for the full deadline)  # slow connectors are dropped after this long instead of delaying the answer
    FETCH_MAX_BYTES: int = 1_500_000
    ALLOW_UNTRUSTED_WEB_SOURCES: bool = False  # if False, only allow-listed authoritative domains from web search

    # --- RAG ---
    EMBED_SYNC_MAX_CHUNKS: int = 24  # newly fetched chunks embedded before answering; the rest are embedded in the background
    EMBED_BATCH_SIZE: int = 32  # chunks per embedding request (local CPU models are automatically limited further)
    CHUNK_SIZE_CHARS: int = 1100
    CHUNK_OVERLAP_CHARS: int = 180
    RAG_TOP_K: int = 8
    UPLOAD_DIR: str = str(ROOT_DIR / "uploads")
    STORE_UPLOADED_FILES: bool = True  # keep the original file on disk; set false on stateless hosts (extracted text + embeddings live in the database)
    MAX_UPLOAD_MB: int = 15

    # --- Billing (manual only) ---
    # There is no payment processor. A user requests PRO/PREMIUM, contacts the admin through one of the channels below (Telegram
    # first), pays outside ANATOVA, and an admin activates the plan by hand (app/services/manual_billing.py).
    # PAYMENTS_MODE=simulated is a development-only shortcut that switches plans without any payment; forced to "disabled" in production.
    PAYMENTS_MODE: str = "simulated"  # simulated | disabled
    FRONTEND_URL: str = ""  # public URL of the web app (password-reset links, CORS); e.g. https://app.anatova.com
    BACKEND_URL: str = ""  # public URL of the API
    RENDER_EXTERNAL_URL: str = ""  # set by Render itself (https://<service>.onrender.com); used when FRONTEND_URL / CORS_ORIGINS were not configured
    MANUAL_BILLING_TELEGRAM_URL: str = ""  # e.g. https://t.me/anatova_support
    MANUAL_BILLING_WHATSAPP_URL: str = ""
    MANUAL_BILLING_EMAIL: str = ""
    # Display-only monthly prices, free text including the currency, e.g. "990 RUB" or "300 EGP" (the UI adds "/ month"). Never used to grant anything.
    MANUAL_PRICE_PRO: str = ""
    MANUAL_PRICE_PREMIUM: str = ""
    DAILY_FX_PRICING: bool = False  # quote USD reference prices in RUB and EGP at the Bank of Russia daily rate (replaces MANUAL_PRICE_*)
    PRICE_USD_PRO: int = 5
    PRICE_USD_PREMIUM: int = 10
    SUPPORT_TELEGRAM_URL: str = ""  # where "forgot password" and other help requests go; falls back to MANUAL_BILLING_TELEGRAM_URL
    PASSWORD_RESET_HOURS: int = 24  # lifetime of an admin-issued password-reset link

    @property
    def email_enabled(self) -> bool:
        p = self.EMAIL_PROVIDER.lower()
        if not self.EMAIL_FROM:
            return False
        return (p in ("brevo", "resend") and bool(self.EMAIL_API_KEY)) or (p == "smtp" and bool(self.SMTP_HOST))

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @field_validator("DATABASE_URL", "VECTOR_DATABASE_URL")
    @classmethod
    def _driver_prefix(cls, v: str) -> str:
        return normalize_database_url(v)

    @property
    def is_test(self) -> bool:
        return self.ENVIRONMENT.lower() == "test"

    @property
    def auto_migrate(self) -> bool:
        """Render has no pre-deploy step on its free plan and sets RENDER=true in every service, so the schema is brought up to date at start-up there
        without anyone having to remember the AUTO_MIGRATE variable."""
        return self.AUTO_MIGRATE or os.environ.get("RENDER", "").lower() == "true"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def vector_url(self) -> str:
        return self.VECTOR_DATABASE_URL or self.DATABASE_URL

    @property
    def frontend_url(self) -> str:
        return (self.FRONTEND_URL or (self.cors_origin_list[0] if self.cors_origin_list else "")).rstrip("/")

    @property
    def support_telegram_url(self) -> str:
        return self.SUPPORT_TELEGRAM_URL or self.MANUAL_BILLING_TELEGRAM_URL

    @property
    def multilingual_languages(self) -> list[str]:
        return [x.strip().lower() for x in self.MULTILINGUAL_LANGUAGES.split(",") if x.strip()]

    @property
    def fallback_order(self) -> list[str]:
        return [p.strip().lower() for p in self.AI_FALLBACK_ORDER.split(",") if p.strip()]


def production_problems(s: Settings) -> list[str]:
    """Configuration that must never reach production. Checked at start-up; every problem is reported at once."""
    from urllib.parse import urlparse

    p: list[str] = []
    dsn = s.DATABASE_URL
    if dsn == "postgresql+psycopg://anatova:anatova@localhost:5433/anatova" or ":anatova@" in dsn or dsn.startswith("sqlite"):
        p.append("DATABASE_URL points at the development database (default credentials or SQLite); use a managed PostgreSQL with its own credentials.")
    origins = s.cors_origin_list
    if not origins or any(not o.startswith("https://") or "localhost" in o or "127.0.0.1" in o for o in origins):
        p.append("CORS_ORIGINS must list only https:// origins of your deployed frontend (no localhost).")
    if not s.frontend_url.startswith("https://") or "localhost" in s.frontend_url or "127.0.0.1" in s.frontend_url:
        p.append("FRONTEND_URL must be the public https URL of the web app.")
    if not s.RATE_LIMIT_ENABLED:
        p.append("RATE_LIMIT_ENABLED must be true.")
    if s.AUTO_CREATE_TABLES:
        p.append("AUTO_CREATE_TABLES must be false: apply schema changes with Alembic migrations.")
    if s.ADMIN_EMAIL and s.ADMIN_PASSWORD:
        from app.core.passwords import validate_password_strength

        err = validate_password_strength(s.ADMIN_PASSWORD)
        if err:
            p.append(f"ADMIN_PASSWORD is too weak: {err}")
    if not (s.MANUAL_BILLING_TELEGRAM_URL or s.MANUAL_BILLING_WHATSAPP_URL or s.MANUAL_BILLING_EMAIL):
        p.append("Set at least one of MANUAL_BILLING_TELEGRAM_URL / MANUAL_BILLING_WHATSAPP_URL / MANUAL_BILLING_EMAIL: otherwise nobody can subscribe.")
    for name in ("MANUAL_BILLING_TELEGRAM_URL", "MANUAL_BILLING_WHATSAPP_URL", "SUPPORT_TELEGRAM_URL"):
        val = getattr(s, name)
        if val and not val.startswith("https://"):
            p.append(f"{name} must be an https:// link (e.g. https://t.me/<username>).")
    if s.EMAIL_PROVIDER.lower() not in ("", "brevo", "resend", "smtp"):
        p.append("EMAIL_PROVIDER must be brevo, resend or smtp (or empty to turn e-mail off).")
    if s.REQUIRE_EMAIL_VERIFICATION and not s.email_enabled:
        p.append("REQUIRE_EMAIL_VERIFICATION needs working e-mail: set EMAIL_PROVIDER, EMAIL_FROM and the provider's credentials, otherwise nobody can finish signing up.")
    if s.REFRESH_COOKIE_SAMESITE.lower() not in ("lax", "strict", "none"):
        p.append("REFRESH_COOKIE_SAMESITE must be lax, strict or none.")
    if s.BACKEND_URL and urlparse(s.BACKEND_URL).scheme != "https":
        p.append("BACKEND_URL must use https.")
    return p


@lru_cache
def get_settings() -> Settings:
    s = Settings()
    if not s.SECRET_KEY:
        if s.is_production:
            raise RuntimeError("SECRET_KEY must be set in production.")
        s.SECRET_KEY = secrets.token_urlsafe(48)
        logger.warning("SECRET_KEY not set; using an ephemeral key (tokens are invalidated on restart).")
    elif s.is_production and len(s.SECRET_KEY) < 32:
        raise RuntimeError("SECRET_KEY must be at least 32 characters in production.")
    if s.RENDER_EXTERNAL_URL:  # Render knows its public address only after the service exists, so it is taken from there unless set explicitly
        own = s.RENDER_EXTERNAL_URL.rstrip("/")
        s.FRONTEND_URL = s.FRONTEND_URL or own
        s.BACKEND_URL = s.BACKEND_URL or own
        if s.CORS_ORIGINS == Settings.model_fields["CORS_ORIGINS"].default:
            s.CORS_ORIGINS = own
    if s.is_production:
        problems = production_problems(s)
        if problems:
            raise RuntimeError("Refusing to start in production with an unsafe configuration:\n - " + "\n - ".join(problems))
    if s.is_production and s.PAYMENTS_MODE == "simulated":
        s.PAYMENTS_MODE = "disabled"  # simulated plan changes are never available in production
        logger.warning("PAYMENTS_MODE=simulated is not allowed in production; plan switching without payment is disabled.")
    return s


settings = get_settings()

