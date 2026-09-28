from __future__ import annotations

import logging
import secrets
from functools import lru_cache
from pathlib import Path

from pydantic import Field, field_validator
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

    # --- Auth ---
    SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_MINUTES: int = 30
    REFRESH_TOKEN_DAYS: int = 14
    MAX_FAILED_LOGINS: int = 8
    LOCKOUT_MINUTES: int = 10
    ADMIN_EMAIL: str = ""
    ADMIN_PASSWORD: str = ""
    ALLOW_REGISTRATION: bool = True
    JWT_ISSUER: str = "anatova"
    JWT_AUDIENCE: str = "anatova-api"
    REFRESH_COOKIE_SAMESITE: str = "lax"  # lax | strict | none ("none" is only for a frontend on a different site; requires https)
    COOKIE_DOMAIN: str = ""  # e.g. .anatova.com when the app and the API are sibling subdomains
    # Number of reverse proxies / load balancers YOU control in front of the app. 0 = trust no forwarding header (safe default);
    # N = take the client address from X-Forwarded-For counting N entries from the right. Needed for correct rate limits and audit IPs.
    TRUSTED_PROXY_COUNT: int = 0
    ALLOWED_HOSTS: str = ""  # optional comma-separated Host header allow-list (e.g. api.anatova.com)
    MAX_REQUEST_BYTES: int = 2_000_000  # JSON request bodies; file uploads use MAX_UPLOAD_MB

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
    LLM_MAX_OUTPUT_TOKENS: int = 2048
    MODEL_DISCOVERY_TTL_SECONDS: int = 900
    CACHE_TTL_SECONDS: int = 3600

    # --- Search / research ---
    SEARCH_PROVIDER: str = "pubmed"  # pubmed | europepmc | tavily | brave | none (PubMed+EuropePMC always usable)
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
    SEARCH_TIMEOUT_SECONDS: float = 20.0
    SEARCH_MAX_RESULTS: int = 8
    LIVE_SEARCH_DEADLINE_SECONDS: float = 25.0  # slow connectors are dropped after this long instead of delaying the answer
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

    # --- Billing ---
    # PAYMENT_PROVIDER selects the real processor: "" (none) | stripe | paddle. PAYMENTS_MODE=simulated is a development-only shortcut that
    # switches plans without any payment; it is ignored when a provider is configured and forced to "disabled" in production.
    PAYMENTS_MODE: str = "simulated"  # simulated | disabled
    PAYMENT_PROVIDER: str = ""
    PAYMENT_TIMEOUT_SECONDS: float = 20.0
    FRONTEND_URL: str = ""  # public URL of the web app (checkout return URLs, CORS); e.g. https://app.anatova.com
    BACKEND_URL: str = ""  # public URL of the API (webhook endpoints are <BACKEND_URL>/api/billing/webhook/<provider>)
    STRIPE_SECRET_KEY: str = ""  # sk_test_... (test mode) or sk_live_...
    STRIPE_WEBHOOK_SECRET: str = ""  # whsec_...
    STRIPE_PRICE_PRO: str = ""  # price_... of the recurring PRO price
    STRIPE_PRICE_PREMIUM: str = ""
    STRIPE_API_VERSION: str = ""  # blank = the account's default API version
    PADDLE_API_KEY: str = ""
    PADDLE_WEBHOOK_SECRET: str = ""
    PADDLE_PRICE_PRO: str = ""  # pri_...
    PADDLE_PRICE_PREMIUM: str = ""
    PADDLE_ENVIRONMENT: str = "sandbox"  # sandbox | production
    # CloudPayments (https://cloudpayments.ru): primary processor for the Russian market. One PublicId/ApiSecret pair serves both
    # test and live cards (there is no separate test key prefix); CLOUDPAYMENTS_TEST_MODE only affects what /api/billing/config reports.
    CLOUDPAYMENTS_PUBLIC_ID: str = ""  # pk_...  (safe to expose to the browser; kept server-side anyway since ANATOVA never renders the widget)
    CLOUDPAYMENTS_API_SECRET: str = ""  # HTTP Basic Auth password for api.cloudpayments.ru, and the HMAC key for Content-HMAC webhook signatures
    CLOUDPAYMENTS_PRICE_PRO: str = ""  # recurring monthly amount for PRO, e.g. "990.00" (CloudPayments has no price-id catalogue: the amount is the price)
    CLOUDPAYMENTS_PRICE_PREMIUM: str = ""
    CLOUDPAYMENTS_CURRENCY: str = "RUB"  # RUB | USD | EUR | GBP
    CLOUDPAYMENTS_TEST_MODE: bool = True  # cosmetic only (shown by /api/billing/config); CloudPayments itself does not key test vs live by credential
    # Manual subscription MVP: a user requests PRO/PREMIUM, contacts the admin through one of these channels, pays outside
    # ANATOVA, and an admin activates the plan by hand. Independent of PAYMENT_PROVIDER; usable even when it is empty.
    MANUAL_BILLING_TELEGRAM_URL: str = ""
    MANUAL_BILLING_WHATSAPP_URL: str = ""
    MANUAL_BILLING_EMAIL: str = ""
    MANUAL_PRICE_PRO_RUB: str = ""  # shown to the user in the contact dialog only; never used to grant anything by itself
    MANUAL_PRICE_PREMIUM_RUB: str = ""
    BILLING_GRACE_DAYS: int = 7  # access kept after a failed renewal payment while the provider retries
    BILLING_PERIOD_SLACK_DAYS: int = 2  # tolerated delay of a renewal webhook past the period end before access lapses
    WEBHOOK_TOLERANCE_SECONDS: int = 300  # replay protection window for webhook signature timestamps
    REFUND_REVOKES_ACCESS: bool = True  # a full refund ends access immediately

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
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def vector_url(self) -> str:
        return self.VECTOR_DATABASE_URL or self.DATABASE_URL

    @property
    def frontend_url(self) -> str:
        return (self.FRONTEND_URL or (self.cors_origin_list[0] if self.cors_origin_list else "")).rstrip("/")

    @property
    def payment_provider_name(self) -> str:
        p = self.PAYMENT_PROVIDER.strip().lower()
        return p if p in ("stripe", "paddle", "cloudpayments") else ""

    @property
    def multilingual_languages(self) -> list[str]:
        return [x.strip().lower() for x in self.MULTILINGUAL_LANGUAGES.split(",") if x.strip()]

    @property
    def fallback_order(self) -> list[str]:
        return [p.strip().lower() for p in self.AI_FALLBACK_ORDER.split(",") if p.strip()]


def stripe_config_problems(s: Settings) -> list[str]:
    """What is missing or malformed for PAYMENT_PROVIDER=stripe. Names and expected shapes only - never the configured values."""
    p: list[str] = []
    key, whsec, pro, prem = s.STRIPE_SECRET_KEY.strip(), s.STRIPE_WEBHOOK_SECRET.strip(), s.STRIPE_PRICE_PRO.strip(), s.STRIPE_PRICE_PREMIUM.strip()
    if not key:
        p.append("STRIPE_SECRET_KEY is required when PAYMENT_PROVIDER=stripe (sk_test_... for the sandbox, sk_live_... for live).")
    elif not key.startswith(("sk_", "rk_")):
        p.append("STRIPE_SECRET_KEY is not a Stripe secret key (expected sk_test_/sk_live_ or a restricted rk_ key; a publishable pk_ key cannot create checkouts).")
    if not whsec:
        p.append("STRIPE_WEBHOOK_SECRET is required when PAYMENT_PROVIDER=stripe (the whsec_... signing secret of your webhook endpoint); without it no webhook can be trusted.")
    elif not whsec.startswith("whsec_"):
        p.append("STRIPE_WEBHOOK_SECRET is malformed (expected the whsec_... signing secret, not an API key).")
    for name, val in (("STRIPE_PRICE_PRO", pro), ("STRIPE_PRICE_PREMIUM", prem)):
        if not val:
            p.append(f"{name} is required when PAYMENT_PROVIDER=stripe (the price_... id of the recurring monthly price).")
        elif not val.startswith("price_"):
            p.append(f"{name} is malformed (expected a price_... id, not a product prod_... id).")
    if pro and pro == prem:
        p.append("STRIPE_PRICE_PRO and STRIPE_PRICE_PREMIUM must be different prices.")
    return p


def _positive_amount(val: str) -> bool:
    try:
        return float(val) > 0
    except ValueError:
        return False


def cloudpayments_config_problems(s: Settings) -> list[str]:
    """What is missing or malformed for PAYMENT_PROVIDER=cloudpayments. Names and expected shapes only - never the configured values."""
    p: list[str] = []
    pub, secret = s.CLOUDPAYMENTS_PUBLIC_ID.strip(), s.CLOUDPAYMENTS_API_SECRET.strip()
    pro, prem = s.CLOUDPAYMENTS_PRICE_PRO.strip(), s.CLOUDPAYMENTS_PRICE_PREMIUM.strip()
    if not pub:
        p.append("CLOUDPAYMENTS_PUBLIC_ID is required when PAYMENT_PROVIDER=cloudpayments (Back Office > API keys > Public ID).")
    if not secret:
        p.append("CLOUDPAYMENTS_API_SECRET is required when PAYMENT_PROVIDER=cloudpayments (Back Office > API keys > API Secret).")
    for name, val in (("CLOUDPAYMENTS_PRICE_PRO", pro), ("CLOUDPAYMENTS_PRICE_PREMIUM", prem)):
        if not val:
            p.append(f"{name} is required when PAYMENT_PROVIDER=cloudpayments (the recurring monthly amount, e.g. '990.00').")
        elif not _positive_amount(val):
            p.append(f"{name} is malformed (expected a positive decimal amount such as '990.00', not a price id: CloudPayments has no price catalogue).")
    if pro and prem and _positive_amount(pro) and _positive_amount(prem) and float(pro) == float(prem):
        p.append("CLOUDPAYMENTS_PRICE_PRO and CLOUDPAYMENTS_PRICE_PREMIUM must be different amounts.")
    if s.CLOUDPAYMENTS_CURRENCY not in ("RUB", "USD", "EUR", "GBP"):
        p.append("CLOUDPAYMENTS_CURRENCY must be one of RUB, USD, EUR, GBP.")
    return p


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
    if s.PAYMENT_PROVIDER.strip() and not s.payment_provider_name:
        p.append("PAYMENT_PROVIDER must be 'stripe', 'paddle', 'cloudpayments' or empty (a misspelling would silently disable billing).")
    if s.payment_provider_name == "stripe":
        p += stripe_config_problems(s)
    elif s.payment_provider_name == "paddle":
        if not s.PADDLE_WEBHOOK_SECRET:
            p.append("PADDLE_WEBHOOK_SECRET is required when PAYMENT_PROVIDER=paddle.")
        if s.PADDLE_ENVIRONMENT not in ("sandbox", "production"):
            p.append("PADDLE_ENVIRONMENT must be 'sandbox' or 'production'.")
    elif s.payment_provider_name == "cloudpayments":
        p += cloudpayments_config_problems(s)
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
    if s.is_production:
        problems = production_problems(s)
        if problems:
            raise RuntimeError("Refusing to start in production with an unsafe configuration:\n - " + "\n - ".join(problems))
    if s.is_production and s.PAYMENTS_MODE == "simulated":
        s.PAYMENTS_MODE = "disabled"  # simulated plan changes are never available in production
        logger.warning("PAYMENTS_MODE=simulated is not allowed in production; plan switching without payment is disabled.")
    return s


settings = get_settings()

