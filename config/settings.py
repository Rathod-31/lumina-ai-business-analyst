"""Application settings loaded from environment / .env via Pydantic BaseSettings.

Single source of truth for configuration. Import the ready-to-use singleton:

    from config.settings import settings
    print(settings.APP_NAME, settings.APP_ENV)
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root = parent of the `config` package directory.
ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = ROOT_DIR / ".env"


def _valid_origin(origin: str) -> bool:
    """Allow exact HTTPS origins and HTTP on local development hosts."""
    if re.search(r"[\x00-\x20\x7f\\?#@%]", origin) or origin.endswith(":"):
        return False
    try:
        url = urlsplit(origin)
        host = url.hostname
        if not host or url.path or url.port == 0:
            return False
    except ValueError:
        return False
    if ":" in host:
        if url.netloc.lower() not in {f"[{host}]", f"[{host}]:{url.port}"}:
            return False
    elif len(host) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in host.split(".")
    ):
        return False
    return url.scheme == "https" or (
        url.scheme == "http" and host in {"localhost", "127.0.0.1", "::1"}
    )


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
    OLLAMA_BASE_URL: str = Field(default="http://localhost:11434", repr=False)
    OLLAMA_MODEL: str = "llama3.1:8b"
    OLLAMA_EMBED_MODEL: str = "bge-large"

    # ---- Databases ----
    POSTGRES_URL: str = Field(default="postgresql://analyst:analyst@localhost:5432/business", repr=False)
    POSTGRES_READONLY_URL: str = Field(default="postgresql://readonly:readonly@localhost:5432/business", repr=False)
    MYSQL_URL: str = Field(default="mysql+mysqlconnector://root:root@localhost:3306/business", repr=False)
    SQLITE_URL: str = Field(default="sqlite:///./sample_data/business.sqlite3", repr=False)

    # ---- Private workspace read pilot (disabled unless explicitly enabled in staging) ----
    WORKSPACE_READ_ENABLED: bool = False
    SUPABASE_URL: str = Field(default="", repr=False)
    SUPABASE_PUBLISHABLE_KEY: str = Field(default="", repr=False)

    # ---- Cache / broker ----
    REDIS_URL: str = Field(default="redis://localhost:6379/0", repr=False)
    CELERY_BROKER_URL: str = Field(default="redis://localhost:6379/1", repr=False)
    CELERY_RESULT_BACKEND: str = Field(default="redis://localhost:6379/2", repr=False)

    # ---- Vector stores ----
    QDRANT_URL: str = Field(default="http://localhost:6333", repr=False)
    QDRANT_API_KEY: str = Field(default="", repr=False)
    CHROMA_HOST: str = "localhost"
    CHROMA_PORT: int = 8000

    # ---- Observability ----
    LANGSMITH_API_KEY: str = Field(default="", repr=False)
    LANGSMITH_PROJECT: str = "ai-business-analyst"
    LANGSMITH_TRACING: bool = False
    OTEL_EXPORTER_OTLP_ENDPOINT: str = Field(default="http://localhost:4317", repr=False)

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
        if self.WORKSPACE_READ_ENABLED and self.APP_ENV not in {"staging", "test"}:
            raise ValueError("Private workspace reads are limited to staging and test")
        if self.JWT_ALGORITHM != "HS256":
            raise ValueError("Use HS256 for the configured symmetric JWT secret")
        if "*" in self.CORS_ORIGINS:
            raise ValueError("Set explicit browser origins")
        if self.APP_ENV in {"staging", "production"}:
            if self.CORS_ORIGINS and not all(
                _valid_origin(item.strip()) for item in self.CORS_ORIGINS.split(",")
            ):
                raise ValueError("CORS_ORIGINS requires exact HTTPS origins or local HTTP origins")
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
            raise ValueError(f"LOG_LEVEL must be one of {allowed}")
        return v


@lru_cache
def get_settings() -> Settings:
    """Cached settings accessor (import-safe, single instance)."""
    return Settings()


# Convenience singleton.
settings = get_settings()
