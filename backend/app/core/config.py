"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List, Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime settings for the Sensei Bot backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    APP_NAME: str = "Sensei Bot"
    ENVIRONMENT: str = "development"
    LOG_LEVEL: str = "INFO"

    DATABASE_URL: str = "sqlite:///./sensei_bot.db"

    JWT_SECRET: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440
    COOKIE_NAME: str = "sensei_access_token"
    CSRF_COOKIE_NAME: str = "sensei_csrf_token"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"

    AUTH_RATE_LIMIT_REQUESTS: int = 40
    AUTH_RATE_LIMIT_WINDOW_SECONDS: int = 60

    CORS_ALLOWED_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    MAX_UPLOAD_BYTES: int = 10 * 1024 * 1024  # 10 MB
    MAX_MESSAGE_CHARS: int = 16000
    UPLOAD_DIR: str = "./uploads"
    SNAPSHOT_DIR: str = "./snapshots"

    # LLM Provider Configuration
    LLM_PROVIDER_MODE: Literal["live", "mock"] = "live"
    NVIDIA_API_KEY: str = ""
    NVIDIA_API_BASE_URL: str = "https://openrouter.ai/api/v1"
    NEMOTRON_MODEL: str = "nvidia/nemotron-3-ultra-550b-a55b:free"
    NEMOTRON_CONTEXT_WINDOW: int = 262144
    NEMOTRON_SUPPORTS_IMAGES: bool = False
    NEMOTRON_MAX_TOKENS: int = 2048
    NEMOTRON_TEMPERATURE: float = 0.6
    NEMOTRON_REASONING_EFFORT: str = "medium"
    NEMOTRON_TIMEOUT_SECONDS: float = 60.0
    NEMOTRON_MAX_RETRIES: int = 2
    NEMOTRON_INPUT_COST_PER_1M: float = 0.0
    NEMOTRON_OUTPUT_COST_PER_1M: float = 0.0

    # Context & Optimization Harness Defaults
    DEFAULT_RESERVED_OUTPUT_TOKENS: int = 1536
    DEFAULT_CONTEXT_BUDGET_TOKENS: int = 12000
    OPT_DEFAULT_MAX_ROLLOUTS: int = 10
    OPT_DEFAULT_MAX_SECONDS: int = 90
    OPT_MIN_QUALITY_THRESHOLD: float = 0.70

    @field_validator("COOKIE_SAMESITE")
    @classmethod
    def validate_samesite(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"lax", "strict", "none"}:
            raise ValueError("COOKIE_SAMESITE must be 'lax', 'strict', or 'none'")
        return normalized

    @field_validator("JWT_ALGORITHM")
    @classmethod
    def validate_jwt_algorithm(cls, value: str) -> str:
        allowed = {"HS256", "HS384", "HS512"}
        upper = value.strip().upper()
        if upper not in allowed:
            raise ValueError(f"JWT_ALGORITHM must be one of {sorted(allowed)}")
        return upper

    @property
    def cors_origins_list(self) -> List[str]:
        return [origin.strip() for origin in self.CORS_ALLOWED_ORIGINS.split(",") if origin.strip()]

    @property
    def upload_path(self) -> Path:
        return Path(self.UPLOAD_DIR)

    @property
    def snapshot_path(self) -> Path:
        return Path(self.SNAPSHOT_DIR)

    @property
    def is_live_llm_configured(self) -> bool:
        return bool(
            self.NVIDIA_API_KEY.strip()
            and self.NVIDIA_API_BASE_URL.strip()
            and self.NEMOTRON_MODEL.strip()
        )

    def validate_critical(self) -> None:
        """Validate core security and database settings on startup."""
        errors: List[str] = []
        secret = self.JWT_SECRET.strip()
        if not secret or secret.startswith("replace-with-") or len(secret) < 16:
            errors.append("JWT_SECRET must be set to a strong random value (at least 16 characters).")
        if not self.DATABASE_URL.strip():
            errors.append("DATABASE_URL must be configured.")
        if errors:
            raise RuntimeError("Invalid application configuration:\n- " + "\n- ".join(errors))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
