"""Configuration loading per SRD §5."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables and .env."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # TMS
    TMS_BASE_URL: str = Field(default="https://d2fx6o52qv8n2b.cloudfront.net")
    TMS_API_KEY: str | None = Field(default=None)

    # Database
    DATABASE_URL: str = Field(default="sqlite:///./dellivery_ndr.db")

    # Eval hooks
    ENABLE_EVAL_HOOKS: bool = Field(default=False)

    # LLM (empty = rules-only mode)
    LLM_PROVIDER: str = Field(default="")
    LLM_MODEL: str = Field(default="")
    LLM_API_KEY: str = Field(default="")

    # Security & Encryption (required)
    PII_HASH_SECRET: str = Field(..., min_length=1)
    DATA_ENCRYPTION_KEY: str = Field(..., min_length=1)

    # Ops Console Auth (required)
    CONSOLE_USER: str = Field(..., min_length=1)
    CONSOLE_PASSWORD: str = Field(..., min_length=1)

    # Scheduler & Outbound
    REMINDER_AFTER_MIN: int = Field(default=30, ge=1)
    HANDOFF_AFTER_MIN: int = Field(default=60, ge=1)
    POLL_INTERVAL_SEC: int = Field(default=300, ge=10)
    OUTBOUND_ENABLED: bool = Field(default=False)
    WEBHOOK_SECRET: str = Field(default="")

    # Bonus Voice Call (§23)
    VOICE_ENABLED: bool = Field(default=False)
    TWILIO_ACCOUNT_SID: str = Field(default="")
    TWILIO_AUTH_TOKEN: str = Field(default="")
    TWILIO_FROM_NUMBER: str = Field(default="")
    PUBLIC_BASE_URL: str = Field(default="")


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
