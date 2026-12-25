"""Application settings loaded from environment / .env via Pydantic BaseSettings.

Single source of truth for configuration. Import the ready-to-use singleton:

    from config.settings import settings
    print(settings.APP_NAME, settings.POSTGRES_URL)
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root = parent of the `config` package directory.
ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"


class Settings(BaseSettings):
    """Typed application configuration."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
        hide_input_in_errors=True,
    )

    # ---- App ----
    APP_NAME: str = "ai-business-analyst"
    APP_ENV: str = "development"
    DEBUG: bool = True
    LOG_LEVEL: str = "INFO"

    # ---- LLM API keys ----
    GROQ_API_KEY: str = Field(default="", repr=False)
    GROQ_API_KEYS: str = Field(default="", repr=False)
    GEMINI_API_KEY: str = Field(default="", repr=False)
    GEMINI_API_KEYS: str = Field(default="", repr=False)

    # ---- Ollama ----
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.1:8b"
    OLLAMA_EMBED_MODEL: str = "bge-large"

    # ---- Databases ----
    POSTGRES_URL: str = "postgresql://analyst:analyst@localhost:5432/business"
    POSTGRES_READONLY_URL: str = "postgresql://readonly:readonly@localhost:5432/business"
    MYSQL_URL: str = "mysql+mysqlconnector://root:root@localhost:3306/business"
    SQLITE_URL: str = "sqlite:///./sample_data/business.sqlite3"

    # ---- Cache / broker ----
    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"

    # ---- Vector stores ----
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: str = Field(default="", repr=False)
    CHROMA_HOST: str = "localhost"
    CHROMA_PORT: int = 8000

    # ---- Observability ----
    LANGSMITH_API_KEY: str = Field(default="", repr=False)
    LANGSMITH_PROJECT: str = "ai-business-analyst"
    LANGSMITH_TRACING: bool = False
    OTEL_EXPORTER_OTLP_ENDPOINT: str = "http://localhost:4317"

    # ---- Security ----
    JWT_SECRET: str = Field(default="change_me", repr=False)
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60

    # ---- Rate limits ----
    API_RATE_LIMIT_PER_MIN: int = 100
    AUTH_RATE_LIMIT_PER_MIN: int = 10
    CORS_ORIGINS: str = ""
    SQL_QUERY_TIMEOUT_SECONDS: int = 30
    SQL_MAX_ROWS: int = 10000

    @property
    def business_path(self) -> Path:
        from sqlalchemy.engine import make_url
        return Path(make_url(self.SQLITE_URL).database).resolve()

    @field_validator("APP_ENV")
    @classmethod
    def validate_environment(cls, value):
        value = value.strip().lower()
        value = {"prod": "production", "dev": "development", "testing": "test"}.get(value, value)
        if value not in {"development", "test", "staging", "production"}:
            raise ValueError("Unknown APP_ENV")
        return value

    @model_validator(mode="after")
    def validate_runtime(self):
        from sqlalchemy.engine import make_url
        from sqlalchemy.exc import ArgumentError
        try:
            url = make_url(self.SQLITE_URL)
        except (ArgumentError, ValueError) as exc:
            raise ValueError("Invalid SQLITE_URL") from exc
        if (url.drivername != "sqlite" or not url.database
                or url.database == ":memory:" or url.query):
            raise ValueError("SQLITE_URL must identify a file-backed SQLite database")
        if min(self.JWT_EXPIRE_MINUTES, self.API_RATE_LIMIT_PER_MIN, self.AUTH_RATE_LIMIT_PER_MIN,
               self.SQL_QUERY_TIMEOUT_SECONDS, self.SQL_MAX_ROWS) < 1:
            raise ValueError("Token lifetime, rate and SQL limits must be positive")
        if self.JWT_ALGORITHM != "HS256":
            raise ValueError("Use HS256 for the configured symmetric JWT secret")
        if "*" in self.CORS_ORIGINS:
            raise ValueError("Set explicit browser origins")
        if self.APP_ENV in {"staging", "production"}:
            secret = self.JWT_SECRET.strip()
            if len(secret) < 32 or secret.lower().startswith(("change", "replace", "your-")) or secret == type(self).model_fields["JWT_SECRET"].default:
                raise ValueError("Set a private JWT_SECRET of at least 32 characters in production")
            if self.DEBUG:
                raise ValueError("Disable DEBUG in production")
        elif self.JWT_SECRET == type(self).model_fields["JWT_SECRET"].default or not self.JWT_SECRET.strip():
            import secrets
            self.JWT_SECRET = secrets.token_urlsafe(48)
        return self

    # ---- Derived helpers ----
    @property
    def root_dir(self) -> Path:
        return ROOT_DIR

    @property
    def groq_api_keys(self) -> List[str]:
        """All Groq keys for multi-key rotation (falls back to single key)."""
        keys = [k.strip() for k in self.GROQ_API_KEYS.split(",") if k.strip()]
        if not keys and self.GROQ_API_KEY:
            keys = [self.GROQ_API_KEY]
        return keys

    @property
    def gemini_api_keys(self) -> List[str]:
        keys = [k.strip() for k in self.GEMINI_API_KEYS.split(",") if k.strip()]
        if not keys and self.GEMINI_API_KEY:
            keys = [self.GEMINI_API_KEY]
        return keys

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production"

    @field_validator("LOG_LEVEL")
    @classmethod
    def _validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        v = v.upper()
        if v not in allowed:
            raise ValueError(f"LOG_LEVEL must be one of {allowed}, got {v!r}")
        return v


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (import-safe, single instance)."""
    return Settings()


# Convenience singleton.
settings = get_settings()
