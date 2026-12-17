import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _env_list(name: str, default: str = "") -> list[str]:
    raw = os.getenv(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


class Settings:
    # Brand — change once, the API responses and docs follow.
    BRAND_NAME: str = os.getenv("BRAND_NAME", "Orbit")

    # AI provider
    AI_MODE: str = os.getenv("AI_MODE", "demo")  # "demo" or "live"
    # Which provider answers Ask AI in live mode: gemini | anthropic | openai
    # (see services/providers). AI_MODEL is its model id; Gemini falls back
    # to GEMINI_MODEL when it is blank.
    AI_PROVIDER: str = os.getenv("AI_PROVIDER", "gemini")
    AI_MODEL: str = os.getenv("AI_MODEL", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-1.5-flash")

    # Model arena - the models that answer side by side, as a comma-separated
    # list of provider:model (optionally =Label), e.g.
    #   gemini:gemini-1.5-flash,anthropic:claude-opus-5-5,openai:some-model=My model
    # Providers: gemini (GEMINI_API_KEY), anthropic (ANTHROPIC_API_KEY),
    # openai (any OpenAI-compatible server: OPENAI_API_KEY + OPENAI_BASE_URL).
    ARENA_MODELS: str = os.getenv("ARENA_MODELS", "")
    # Orbit's own fill-in-the-blanks answer competes too, as a baseline.
    ARENA_INCLUDE_TEMPLATE: bool = os.getenv("ARENA_INCLUDE_TEMPLATE", "true").lower() != "false"
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_BASE_URL: str = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")

    # Abuse / cost safeguards — see app/services/rate_limiter.py
    AI_DAILY_LIMIT: int = int(os.getenv("AI_DAILY_LIMIT", "5"))
    AI_MAX_PROMPT_LENGTH: int = int(os.getenv("AI_MAX_PROMPT_LENGTH", "300"))
    AI_MAX_RESPONSE_LENGTH: int = int(os.getenv("AI_MAX_RESPONSE_LENGTH", "1200"))
    AI_REQUEST_TIMEOUT_SECONDS: int = int(os.getenv("AI_REQUEST_TIMEOUT_SECONDS", "15"))
    AI_CACHE_TTL_SECONDS: int = int(os.getenv("AI_CACHE_TTL_SECONDS", "3600"))

    # CORS — comma-separated list of allowed origins, plus local dev defaults.
    CORS_ALLOWED_ORIGINS: list[str] = _env_list(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173",
    )

    # ---- Upload size and analysis limits --------------------------------
    # Sized for a small (512 MB) instance. Raise them together on a bigger
    # box: a spreadsheet costs roughly 10x its file size in memory once parsed.
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", "25"))
    # Rows beyond this are not read; the response says so (never silently).
    MAX_ROWS: int = int(os.getenv("MAX_ROWS", "300000"))
    # ...and a very wide file hits this first (rows x columns).
    MAX_CELLS: int = int(os.getenv("MAX_CELLS", "4000000"))
    # What the browser receives for the interactive dashboard. Above this the
    # dashboard works on an even sample and scales its totals back up.
    MAX_DASHBOARD_ROWS: int = int(os.getenv("MAX_DASHBOARD_ROWS", "60000"))
    MAX_DASHBOARD_CELLS: int = int(os.getenv("MAX_DASHBOARD_CELLS", "1200000"))

    # ---- Many users at once ---------------------------------------------
    # Analyses run in worker threads; this many may run at the same time and
    # this many more may wait before new ones are told to retry.
    MAX_CONCURRENT_ANALYSES: int = int(os.getenv("MAX_CONCURRENT_ANALYSES", "2"))
    MAX_QUEUED_ANALYSES: int = int(os.getenv("MAX_QUEUED_ANALYSES", "8"))
    MAX_ANALYSES_PER_CLIENT: int = int(os.getenv("MAX_ANALYSES_PER_CLIENT", "2"))
    ANALYSIS_QUEUE_TIMEOUT_SECONDS: int = int(os.getenv("ANALYSIS_QUEUE_TIMEOUT_SECONDS", "45"))
    # Parsed uploads are kept in memory under an unguessable id so follow-up
    # requests don't re-upload the file. 0 MB disables the memory cache;
    # a dataset leaves it after DATASET_TTL_SECONDS without use.
    DATASET_CACHE_MB: int = int(os.getenv("DATASET_CACHE_MB", "160"))
    DATASET_TTL_SECONDS: int = int(os.getenv("DATASET_TTL_SECONDS", "1800"))

    # ---- Persistent storage ---------------------------------------------
    # The uploaded file itself is kept on disk, so an id still works after
    # the parsed copy has left memory or the server has restarted (see
    # services/blob_store.py). DATASET_DISK_MB=0 turns this off: memory only.
    DATASET_DIR: str = os.getenv("DATASET_DIR", "") or str(Path(__file__).resolve().parent.parent / ".orbit-data")
    DATASET_DISK_MB: int = int(os.getenv("DATASET_DISK_MB", "512"))
    # A stored file is deleted after this long without use...
    DATASET_RETENTION_SECONDS: int = int(os.getenv("DATASET_RETENTION_SECONDS", str(24 * 3600)))
    # ...and at this age however much it is used.
    DATASET_MAX_AGE_SECONDS: int = int(os.getenv("DATASET_MAX_AGE_SECONDS", str(7 * 24 * 3600)))
    # How often expired and crash-orphaned files are swept away.
    DATASET_SWEEP_SECONDS: int = int(os.getenv("DATASET_SWEEP_SECONDS", "300"))

    # Request body cap: the upload limit plus multipart overhead, unless
    # set explicitly.
    MAX_REQUEST_BODY_BYTES: int = int(os.getenv("MAX_REQUEST_BODY_BYTES", "0")) or (MAX_UPLOAD_MB * 1024 * 1024 + 1024 * 1024)

    ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")
    LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

    # How many reverse proxies sit in front of this server, each appending to
    # X-Forwarded-For. The client address is taken that many entries from the
    # right; anything further left is client-supplied and never trusted (see
    # utils/security.py). 0 = no proxy: ignore the header.
    TRUSTED_PROXY_HOPS: int = max(0, int(os.getenv("TRUSTED_PROXY_HOPS", "1")))
    # A header the hosting platform sets to the client address, overwriting
    # whatever the caller sent (e.g. True-Client-IP behind Cloudflare). Used
    # in preference to X-Forwarded-For when present. Leave blank unless the
    # platform is known to overwrite it - otherwise a caller could forge it.
    CLIENT_IP_HEADER: str = os.getenv("CLIENT_IP_HEADER", "").strip()

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024

    @property
    def is_production(self) -> bool:
        return self.ENVIRONMENT.lower() == "production"

    @property
    def is_live_ai(self) -> bool:
        # Imported here: the provider registry itself reads these settings.
        from app.services import providers

        return providers.live() is not None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
