"""Application configuration using Pydantic BaseSettings."""
# ruff: noqa: I001 - Imports structured for Jinja2 template conditionals

from pathlib import Path
from typing import Literal

from pydantic import field_validator, ValidationInfo
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL


def find_env_file() -> Path | None:
    """Find .env file in current or parent directories."""
    current = Path.cwd()
    for path in [current, current.parent]:
        env_file = path / ".env"
        if env_file.exists():
            return env_file
    return None


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(
        env_file=find_env_file(),
        env_ignore_empty=True,
        extra="ignore",
    )

    PROJECT_NAME: str = "pooka"
    API_V1_STR: str = "/api/v1"
    DEBUG: bool = False
    DB_ECHO: bool = (
        False  # Set DB_ECHO=true to log SQL queries (latency + log-noise drain by default)
    )
    ENVIRONMENT: Literal["development", "local", "staging", "production"] = "local"
    TIMEZONE: str = "UTC"  # IANA timezone (e.g. "UTC", "Europe/Warsaw", "America/New_York")
    MODELS_CACHE_DIR: Path = Path("./models_cache")
    MEDIA_DIR: Path = Path("./media")
    MAX_UPLOAD_SIZE_MB: int = 50  # Max file upload size in MB
    # Soft per-org storage cap surfaced on /billing — not enforced yet (5 GB).
    STORAGE_SOFT_LIMIT_BYTES: int = 5 * 1024 * 1024 * 1024

    SQLITE_DB_PATH: Path | None = None

    @field_validator("PROJECT_NAME")
    @classmethod
    def migrate_template_project_name(cls, value: str) -> str:
        """Recognize the default in .env files created before the rename."""
        return "pooka" if value == "agent_kit" else value

    @property
    def sqlite_db_path(self) -> Path:
        """Absolute filesystem path shared by the runtime and Alembic."""
        if self.SQLITE_DB_PATH is not None:
            return self.SQLITE_DB_PATH.resolve()
        current = self.MEDIA_DIR / "pooka.sqlite3"
        previous = self.MEDIA_DIR / "agent_kit.sqlite3"
        if not current.exists() and previous.is_file():
            return previous.resolve()
        return current.resolve()

    @property
    def DATABASE_URL(self) -> URL:
        """SQLite URL for async application sessions."""
        return URL.create("sqlite+aiosqlite", database=str(self.sqlite_db_path))

    @property
    def DATABASE_URL_SYNC(self) -> URL:
        """SQLite URL for synchronous Alembic migrations."""
        return self.DATABASE_URL.set(drivername="sqlite+pysqlite")

    SECRET_KEY: str = "change-me-in-production-use-openssl-rand-hex-32"

    @field_validator("SECRET_KEY")
    @classmethod
    def validate_secret_key(cls, v: str, info: ValidationInfo) -> str:
        """Validate SECRET_KEY is secure in production."""
        if len(v) < 32:
            raise ValueError("SECRET_KEY must be at least 32 characters long")
        env = info.data.get("ENVIRONMENT", "local") if info.data else "local"
        if v == "change-me-in-production-use-openssl-rand-hex-32" and env == "production":
            raise ValueError(
                "SECRET_KEY must be changed in production! "
                "Generate a secure key with: openssl rand -hex 32"
            )
        return v

    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30  # 30 minutes
    REFRESH_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days
    ALGORITHM: str = "HS256"

    # Public URL of the frontend; used to build OAuth redirect targets and
    # Stripe checkout/portal return URLs. Always declared (not gated) because
    # the billing model_validator references it unconditionally.
    FRONTEND_URL: str = "http://localhost:3000"

    API_KEY: str = "change-me-in-production"
    API_KEY_HEADER: str = "X-API-Key"

    @field_validator("API_KEY")
    @classmethod
    def validate_api_key(cls, v: str, info: ValidationInfo) -> str:
        """Validate API_KEY is set in production."""
        env = info.data.get("ENVIRONMENT", "local") if info.data else "local"
        if v == "change-me-in-production" and env == "production":
            raise ValueError(
                "API_KEY must be changed in production! "
                "Generate a secure key with: openssl rand -hex 32"
            )
        return v

    OPENAI_API_KEY: str = ""
    ANTHROPIC_API_KEY: str = ""
    GOOGLE_API_KEY: str = ""
    OPENROUTER_API_KEY: str = ""
    # Multi-provider: model can come from any installed SDK. Prefix with the
    # provider name (`openai/gpt-5.5`, `anthropic/claude-opus-4-7`,
    # `google/gemini-2.5-flash`, `openrouter/anthropic/claude-opus-4-7`)
    # so the dispatcher in agents/assistant.py routes to the right backend.
    AI_MODEL: str = "anthropic/claude-opus-5-5"
    AI_TEMPERATURE: float = 0.7
    AI_THINKING_ENABLED: bool = False
    AI_THINKING_EFFORT: str = "medium"  # "low", "medium", "high"
    AI_AVAILABLE_MODELS: list[str] = [
        "anthropic/claude-opus-5-5",
        "anthropic/claude-fable-5-2",
        "anthropic/claude-sonnet-5-5",
        "anthropic/claude-haiku-5-5",
        "openai/gpt-5.5",
        "openai/gpt-5.5-pro",
        "openai/gpt-5.4",
        "openai/gpt-5-mini",
        "openai/gpt-4.1",
        "anthropic/claude-opus-4-7",
        "anthropic/claude-sonnet-4-6",
        "anthropic/claude-haiku-4-5-20251001",
        "google/gemini-2.5-flash",
        "google/gemini-2.5-pro",
        # OpenRouter (proxies many providers)
        "openrouter/anthropic/claude-opus-4-7",
        "openrouter/deepseek/deepseek-r1",
    ]
    AI_FRAMEWORK: str = "pydantic_ai"
    LLM_PROVIDER: str = "all"

    # === OfficeCLI (document tools) ===
    # Off: no document tools, no officecli processes, no Office guidance in the prompt.
    OFFICE_TOOLS_ENABLED: bool = True
    # Binary name or path. `make officecli` installs a pinned, checksum-verified
    # build into backend/.bin/, which is picked up automatically when this is
    # left at the default and `officecli` is not on PATH.
    OFFICECLI_BIN: str = "officecli"
    OFFICECLI_TIMEOUT_SECONDS: float = 120.0
    # Per-conversation document workspaces live under this directory:
    # {OFFICE_WORKSPACE_DIR}/{conversation_id}/
    OFFICE_WORKSPACE_DIR: Path = Path("./media/workspaces")
    OFFICE_MAX_FILE_MB: int = 50
    # Max characters of command output returned to the model per tool call.
    OFFICE_MAX_OUTPUT_CHARS: int = 20_000
    # Let documents pull images/models from http(s) URLs. Off by default: the
    # server would fetch any URL the model writes into a property (SSRF).
    OFFICE_ALLOW_REMOTE_RESOURCES: bool = False

    # === A2UI (agent-generated UI) ===
    A2UI_ENABLED: bool = True
    # "express" (compact DSL, fewer tokens) or "json" (A2UI JSON messages).
    A2UI_INFERENCE_FORMAT: Literal["express", "json"] = "express"
    # Let agent-built UI load images/video/audio from https:// URLs. Off by
    # default: a URL the model writes (or a prompt injection makes it write)
    # can carry conversation data to another server when the browser loads it.
    A2UI_ALLOW_REMOTE_MEDIA: bool = False

    # === Archify (native diagrams) ===
    # Off: no diagram tools, no Node processes, no diagram guidance or skill.
    ARCHIFY_ENABLED: bool = True
    # Package directory holding bin/archify.mjs. Empty: backend/.bin/archify
    # (installed by `make archify`, pinned and checksum-verified).
    ARCHIFY_DIR: str = ""
    # Node runtime for Archify (18+) and kordoc (20+).
    NODE_BIN: str = "node"
    ARCHIFY_TIMEOUT_SECONDS: float = 60.0
    # "standard" is lenient enough for chat; "showcase" adds stricter
    # composition checks (more model retries, more polished output).
    ARCHIFY_QUALITY: Literal["standard", "showcase"] = "standard"

    # === kordoc (HWP and HWPX attachments) ===
    KORDOC_ENABLED: bool = True
    # Empty: use the pinned local install from `make kordoc`.
    KORDOC_DIR: str = ""
    KORDOC_TIMEOUT_SECONDS: float = 30.0

    # Document inference and PII detection are configured independently.
    DOCUMENT_LOCAL_BASE_URL: str = "http://127.0.0.1:11434/v1"
    DOCUMENT_LOCAL_MODEL: str = ""
    DOCUMENT_EXTERNAL_MODEL: str = ""
    DOCUMENT_COMPANY_BASE_URL: str = ""
    DOCUMENT_COMPANY_MODEL: str = ""
    DOCUMENT_COMPANY_API_KEY: str = ""
    DOCUMENT_NER_MANIFEST: Path | None = None
    DOCUMENT_NER_MANIFEST_SHA256: str = ""
    PII_PROXY_TOKEN: str = ""

    # === Personal data protection (pseudonymisation before the cloud model) ===
    # off   — nothing is masked (default)
    # rules — regex + checksums find structured IDs (phone, e-mail, RRN, card, …);
    #         no model, negligible CPU/RAM
    # local — rules + a local OpenAI-compatible model (Ollama, LM Studio, vLLM)
    #         that also finds names, addresses and organisations
    PII_MODE: Literal["off", "rules", "local"] = "off"
    PII_LOCAL_BASE_URL: str = "http://localhost:11434/v1"
    PII_LOCAL_MODEL: str = ""
    PII_LOCAL_TIMEOUT_SECONDS: float = 30.0
    # True: refuse the turn when the configured tier cannot run (e.g. the local
    # model is down). False: fall back to rules and tell the user.
    PII_STRICT: bool = False
    # Images cannot be masked; withhold them from the model while PII mode is on.
    PII_BLOCK_IMAGES: bool = True

    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8080",
    ]
    CORS_ALLOW_CREDENTIALS: bool = True
    CORS_ALLOW_METHODS: list[str] = ["*"]
    CORS_ALLOW_HEADERS: list[str] = ["*"]

    @field_validator("CORS_ORIGINS")
    @classmethod
    def validate_cors_origins(cls, v: list[str], info: ValidationInfo) -> list[str]:
        """Warn if CORS_ORIGINS is too permissive in production."""
        env = info.data.get("ENVIRONMENT", "local") if info.data else "local"
        if "*" in v and env == "production":
            raise ValueError(
                "CORS_ORIGINS cannot contain '*' in production! Specify explicit allowed origins."
            )
        return v


settings = Settings()
