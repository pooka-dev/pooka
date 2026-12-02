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
    AI_MODEL: Literal["cli", "demo"] = "cli"

    @field_validator("AI_MODEL", mode="before")
    @classmethod
    def migrate_chat_mode(cls, value: object) -> str:
        """Older .env files named API models here. Route those installs to the CLIs."""
        return "demo" if value == "demo" else "cli"

    @property
    def scripted_demo_enabled(self) -> bool:
        return self.AI_MODEL == "demo" and self.ENVIRONMENT in {"local", "development"}

    OFFICE_TOOLS_ENABLED: bool = True
    OFFICECLI_BIN: str = "officecli"
    OFFICECLI_TIMEOUT_SECONDS: float = 120.0
    OFFICE_WORKSPACE_DIR: Path = Path("./media/workspaces")
    OFFICE_MAX_FILE_MB: int = 50
    OFFICE_MAX_OUTPUT_CHARS: int = 20_000
    # Off by default to keep document properties from making arbitrary HTTP requests.
    OFFICE_ALLOW_REMOTE_RESOURCES: bool = False

    A2UI_ENABLED: bool = True
    A2UI_INFERENCE_FORMAT: Literal["express", "json"] = "express"
    # Remote media URLs can leak conversation data in browser requests.
    A2UI_ALLOW_REMOTE_MEDIA: bool = False

    ARCHIFY_ENABLED: bool = True
    ARCHIFY_DIR: str = ""
    NODE_BIN: str = "node"
    ARCHIFY_TIMEOUT_SECONDS: float = 60.0
    ARCHIFY_QUALITY: Literal["standard", "showcase"] = "standard"

    KORDOC_ENABLED: bool = True
    KORDOC_DIR: str = ""
    KORDOC_TIMEOUT_SECONDS: float = 30.0

    DOCUMENT_LOCAL_BASE_URL: str = "http://127.0.0.1:11434/v1"
    DOCUMENT_LOCAL_MODEL: str = ""
    DOCUMENT_EXTERNAL_MODEL: str = ""
    DOCUMENT_COMPANY_BASE_URL: str = ""
    DOCUMENT_COMPANY_MODEL: str = ""
    DOCUMENT_COMPANY_API_KEY: str = ""
    DOCUMENT_NER_MANIFEST: Path | None = None
    DOCUMENT_NER_MANIFEST_SHA256: str = ""
    FILE_PSEUDONYMS_REMOVE_XLSX_PRINTER_SETTINGS: bool = True
    DOCUMENT_TEXT_REVIEW_EXPERIMENT: Literal["off", "manual", "candidates"] = "off"
    PII_PROXY_TOKEN: str = ""

    PII_MODE: Literal["off", "rules", "local"] = "off"
    # Opt-in usage statistics (GA4 Measurement Protocol). Unset in development and test builds.
    ANALYTICS_MEASUREMENT_ID: str | None = None
    ANALYTICS_API_SECRET: str | None = None
    ANALYTICS_DEBUG: bool = False
    PII_LOCAL_BASE_URL: str = "http://localhost:11434/v1"
    PII_LOCAL_MODEL: str = ""
    PII_LOCAL_TIMEOUT_SECONDS: float = 30.0
    PII_STRICT: bool = False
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
