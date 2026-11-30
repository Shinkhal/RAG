import logging
import os
import sys
from typing import Optional

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - production can provide env vars directly

    def load_dotenv() -> None:  # type: ignore[no-redef]
        return None


load_dotenv()


# =====================================
# HELPERS
# =====================================


def required(key: str) -> str:
    value = os.getenv(key)
    if not value:
        raise ValueError(f"❌ Missing environment variable: {key}")
    return value


def optional(key: str, default: str = "") -> str:
    return os.getenv(key, default)


def number(key: str, default: Optional[int] = None) -> int:
    raw = os.getenv(key)

    if raw is None:
        if default is not None:
            return default
        raise ValueError(f"❌ Missing environment variable: {key}")

    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"❌ {key} must be a number")


def optional_number(key: str) -> Optional[int]:
    raw = os.getenv(key)
    if raw is None:
        return None

    try:
        return int(raw)
    except ValueError:
        return None


# =====================================
# ENV CONFIG
# =====================================


class GetEnv:
    # ---------- APP ----------
    class app:
        @staticmethod
        def env():
            return optional("APP_ENV", optional("NODE_ENV", "development"))

        @staticmethod
        def port():
            return number("PORT", 8000)

        @staticmethod
        def is_prod():
            return GetEnv.app.env() == "production"

        @staticmethod
        def is_dev():
            return not GetEnv.app.is_prod()

    # ---------- CLIENT ----------
    class client:
        @staticmethod
        def url():
            return optional("FRONTEND_URL")

    # ---------- DATABASE ----------
    class database:
        @staticmethod
        def url():
            database_url = optional("DATABASE_URL")
            if database_url:
                return database_url

            raise ValueError("❌ DATABASE_URL must be set")

        @staticmethod
        def source() -> str:
            database_url = optional("DATABASE_URL")
            if database_url:
                return "DATABASE_URL"

            return "missing"

    # ---------- REDIS ----------
    class redis:
        @staticmethod
        def url():
            return optional("UPSTASH_REDIS_REST_URL") or optional("REDIS_URL")

        @staticmethod
        def token():
            return optional("UPSTASH_REDIS_REST_TOKEN") or optional("REDIS_TOKEN")

    # ---------- BACKEND ----------
    class backend:
        @staticmethod
        def public_url():
            return optional("BACKEND_PUBLIC_URL")

    # ---------- CLOUDINARY ----------
    class cloudinary:
        @staticmethod
        def cloud_name():
            return optional("CLOUDINARY_CLOUD_NAME")

        @staticmethod
        def api_key():
            return optional("CLOUDINARY_API_KEY")

        @staticmethod
        def api_secret():
            return optional("CLOUDINARY_API_SECRET")

    # =====================================
    # VALIDATION
    # =====================================

    @staticmethod
    def validate():
        logger = logging.getLogger("rag.config")
        logger.info("Validating environment")

        try:
            GetEnv.database.url()
            logger.info("Environment validation passed")
        except Exception as e:
            logger.error("Environment validation failed: %s", e)
            sys.exit(1)


# Production validation runs during app startup (after logging is configured),
# not as an import side effect, so failures are captured in the log files.


class EnvSettings:
    class _AppNamespace:
        def env(self) -> str:
            return GetEnv.app.env()

        def port(self) -> int:
            return GetEnv.app.port()

        def is_prod(self) -> bool:
            return GetEnv.app.is_prod()

        def is_dev(self) -> bool:
            return GetEnv.app.is_dev()

    class _DatabaseNamespace:
        def url(self) -> str:
            return GetEnv.database.url()

        def source(self) -> str:
            return GetEnv.database.source()

    class _RedisNamespace:
        def url(self) -> str:
            return GetEnv.redis.url()

        def token(self) -> str:
            return GetEnv.redis.token()

    class _CloudinaryNamespace:
        def cloud_name(self) -> str:
            return GetEnv.cloudinary.cloud_name()

        def api_key(self) -> str:
            return GetEnv.cloudinary.api_key()

        def api_secret(self) -> str:
            return GetEnv.cloudinary.api_secret()

    @property
    def app(self) -> "EnvSettings._AppNamespace":
        return EnvSettings._AppNamespace()

    @property
    def database(self) -> "EnvSettings._DatabaseNamespace":
        return EnvSettings._DatabaseNamespace()

    @property
    def redis(self) -> "EnvSettings._RedisNamespace":
        return EnvSettings._RedisNamespace()

    @property
    def cloudinary(self) -> "EnvSettings._CloudinaryNamespace":
        return EnvSettings._CloudinaryNamespace()

    @property
    def app_env(self) -> str:
        return GetEnv.app.env()

    @property
    def is_production(self) -> bool:
        return GetEnv.app.is_prod()

    @property
    def database_url(self) -> str:
        return GetEnv.database.url()

    @property
    def resolved_database_url(self) -> str:
        return self.database_url

    @property
    def database_url_source(self) -> str:
        return GetEnv.database.source()

    @property
    def gemini_api_key(self) -> str:
        return optional("GEMINI_API_KEY")

    @property
    def openai_api_key(self) -> str:
        return optional("OPENAI_API_KEY")

    @property
    def voyage_api_key(self) -> str:
        return optional("VOYAGE_API_KEY")

    @property
    def openai_base_url(self) -> str:
        return optional("OPENAI_BASE_URL", "https://api.openai.com/v1")

    @property
    def anthropic_api_key(self) -> str:
        return optional("ANTHROPIC_API_KEY")

    @property
    def anthropic_base_url(self) -> str:
        return optional("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1")

    @property
    def r2_account_id(self) -> str:
        return optional("R2_ACCOUNT_ID")

    @property
    def r2_access_key_id(self) -> str:
        return optional("R2_ACCESS_KEY_ID")

    @property
    def r2_secret_access_key(self) -> str:
        return optional("R2_SECRET_ACCESS_KEY")

    @property
    def r2_bucket_name(self) -> str:
        return optional("R2_BUCKET_NAME", "documents")

    @property
    def r2_endpoint(self) -> str:
        return f"https://{self.r2_account_id}.r2.cloudflarestorage.com"

    @property
    def redis_url(self) -> str:
        return optional("REDIS_URL", "redis://localhost:6379")

    @property
    def redis_token(self) -> str:
        return optional("REDIS_TOKEN")

    @property
    def redis_rest_url(self) -> str:
        return optional("UPSTASH_REDIS_REST_URL")

    @property
    def redis_rest_token(self) -> str:
        return optional("UPSTASH_REDIS_REST_TOKEN")

    @property
    def query_cache_ttl_seconds(self) -> int:
        return number("QUERY_CACHE_TTL_SECONDS", 3600)

    @property
    def free_tier_provider(self) -> str:
        """Generation provider for the free tier ("groq" or "gemini")."""
        return optional("FREE_TIER_PROVIDER", "groq").strip().lower()

    @property
    def free_tier_model(self) -> str:
        """Gemini model used by the free tier (and as its fallback)."""
        return optional("FREE_TIER_MODEL", "gemini-3.5-flash-lite")

    @property
    def groq_model(self) -> str:
        return optional("GROQ_MODEL", "openai/gpt-oss-120b")

    @property
    def groq_api_key(self) -> str:
        return optional("GROQ_API_KEY")

    @property
    def groq_base_url(self) -> str:
        return optional("GROQ_BASE_URL", "https://api.groq.com/openai/v1").rstrip("/")

    @property
    def groq_reasoning_effort(self) -> str:
        return optional("GROQ_REASONING_EFFORT").strip().lower()

    @property
    def pro_tier_model(self) -> str:
        return optional("PRO_TIER_MODEL", "gpt-4o-mini")

    @property
    def enterprise_tier_model(self) -> str:
        return optional("ENTERPRISE_TIER_MODEL", "claude-3-5-sonnet-20241022")

    @property
    def max_chunk_size(self) -> int:
        return number("MAX_CHUNK_SIZE", 2048)

    @property
    def chunk_overlap(self) -> int:
        return number("CHUNK_OVERLAP", 256)

    @property
    def embedding_batch_size(self) -> int:
        return number("EMBEDDING_BATCH_SIZE", 100)

    @property
    def embedding_model(self) -> str:
        return optional("EMBEDDING_MODEL", "gemini-embedding-2")

    @property
    def embedding_output_dimensionality(self) -> int:
        return number("EMBEDDING_OUTPUT_DIMENSIONALITY", 768)

    @property
    def default_top_k(self) -> int:
        return number("DEFAULT_TOP_K", 5)

    @property
    def summary_context_chars(self) -> int:
        return number("SUMMARY_CONTEXT_CHARS", 50000)

    @property
    def min_retrieval_score(self) -> float:
        raw = optional("MIN_RETRIEVAL_SCORE", "0.5")
        return float(raw)

    @property
    def ivfflat_probes(self) -> int:
        probes = number("IVFFLAT_PROBES", 10)
        if probes < 1:
            raise ValueError("IVFFLAT_PROBES must be at least 1")
        return probes

    @property
    def log_level(self) -> str:
        return optional("LOG_LEVEL", "INFO")

    @property
    def log_format(self) -> str:
        value = optional("LOG_FORMAT", "text").strip().lower()
        return value if value in {"text", "json"} else "text"

    @property
    def log_to_file(self) -> bool:
        return optional("LOG_TO_FILE", "true").strip().lower() in {"1", "true", "yes", "on"}

    @property
    def log_dir(self) -> str:
        return optional("LOG_DIR", "logs")

    @property
    def log_filename(self) -> str:
        return optional("LOG_FILENAME", "rag.log")

    @property
    def log_max_bytes(self) -> int:
        return max(0, number("LOG_MAX_BYTES", 10 * 1024 * 1024))

    @property
    def log_backup_count(self) -> int:
        return max(0, number("LOG_BACKUP_COUNT", 5))

    @property
    def tavily_api_key(self) -> str:
        return optional("TAVILY_API_KEY")

    @property
    def max_pdf_size_mb(self) -> int:
        return number("MAX_PDF_SIZE_MB", 10)

    @property
    def max_upload_size_mb(self) -> int:
        return number("MAX_UPLOAD_SIZE_MB", 10)

    @property
    def max_uploads_per_hour(self) -> int:
        return number("MAX_UPLOADS_PER_HOUR", 20)

    @property
    def worker_poll_interval_seconds(self) -> float:
        return float(optional("INGEST_WORKER_POLL_INTERVAL_SECONDS", "1"))

    @property
    def ingest_worker_lease_minutes(self) -> int:
        return number("INGEST_WORKER_LEASE_MINUTES", 30)

    @property
    def cors_allowed_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in optional("CORS_ALLOWED_ORIGINS").split(",")
            if origin.strip()
        ]

    @property
    def max_pdf_uploads_per_hour(self) -> int:
        return number("MAX_PDF_UPLOADS_PER_HOUR", 20)

    @property
    def rate_limit_tier_max(self) -> dict[str, int]:
        return {
            "free": number("RATE_LIMIT_FREE", 50),
            "pro": number("RATE_LIMIT_PRO", 500),
            "enterprise": number("RATE_LIMIT_ENTERPRISE", -1),
        }

    @property
    def rate_limit_window_seconds(self) -> int:
        return number("RATE_LIMIT_WINDOW_SECONDS", 60)

    @property
    def trust_proxy_headers(self) -> bool:
        """Use X-Forwarded-For/X-Real-IP for client identity (behind a proxy only)."""
        return optional("TRUST_PROXY_HEADERS", "false").lower() in {"1", "true", "yes", "on"}

    @property
    def enable_bm25(self) -> bool:
        """Enable BM25 keyword search alongside vector similarity."""
        return optional("ENABLE_BM25", "true").lower() == "true"

    @property
    def enable_pdf_ocr(self) -> bool:
        return optional("ENABLE_PDF_OCR", "false").lower() == "true"

    @property
    def enable_query_rewriting(self) -> bool:
        """Enable LLM-based query rewriting for better retrieval."""
        return optional("ENABLE_QUERY_REWRITING", "false").lower() == "true"

    @property
    def enable_reranking(self) -> bool:
        """Enable cross-encoder reranking of retrieved chunks."""
        return optional("ENABLE_RERANKING", "false").lower() == "true"

    @property
    def enable_parent_context(self) -> bool:
        """Fetch parent document context around retrieved chunks."""
        return optional("ENABLE_PARENT_CONTEXT", "false").lower() == "true"

    @property
    def parent_context_window(self) -> int:
        """Number of chunks to fetch before/after each retrieved chunk."""
        return number("PARENT_CONTEXT_WINDOW", 1)

    @property
    def topic_threshold(self) -> float:
        """Minimum topic overlap for high-confidence retrieval."""
        return number("TOPIC_THRESHOLD", 15) / 100.0

    @property
    def min_keyword_matches(self) -> int:
        """Minimum keyword matches for strong lexical signal."""
        return number("MIN_KEYWORD_MATCHES", 3)

    @property
    def frontend_url(self) -> str:
        return optional("FRONTEND_URL", "http://localhost:5173").rstrip("/")

    @property
    def resend_api_key(self) -> str:
        explicit_key = optional("RESEND_API_KEY")
        if explicit_key:
            return explicit_key
        # Backward-compatible with the existing Render configuration: Resend's
        # SMTP password is its API key, so reuse it for HTTPS delivery when the
        # configured SMTP host is Resend.
        if optional("SMTP_HOST").strip().lower() == "smtp.resend.com":
            return optional("SMTP_PASSWORD")
        return ""

    @property
    def smtp_host(self) -> str:
        return optional("SMTP_HOST")

    @property
    def smtp_port(self) -> int:
        return number("SMTP_PORT", 587)

    @property
    def smtp_user(self) -> str:
        return optional("SMTP_USER")

    @property
    def smtp_password(self) -> str:
        return optional("SMTP_PASSWORD")

    @property
    def smtp_from_email(self) -> str:
        return optional("SMTP_FROM_EMAIL") or self.smtp_user

    @property
    def smtp_use_tls(self) -> bool:
        return optional("SMTP_USE_TLS", "true").lower() == "true"


def get_settings() -> EnvSettings:
    """Return the shared env accessor used by the app (cached singleton)."""
    if not hasattr(get_settings, "_instance"):
        get_settings._instance = EnvSettings()
    return get_settings._instance


def get_env() -> GetEnv:
    """Return the shared env accessor used by legacy config modules."""
    return GetEnv
