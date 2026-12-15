"""Application settings, read from environment variables and backend/.env."""

import re
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]

# The Vite development server
DEVELOPMENT_ORIGINS = ["http://127.0.0.1:5173", "http://localhost:5173"]
ORIGIN = re.compile(r"https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?")


class Settings(BaseSettings):
    """Each field maps to a NEXUS_ variable. Defaults are the safe choice."""

    model_config = SettingsConfigDict(
        # backend/.env also holds values for Docker and migrations
        env_prefix="NEXUS_",
        env_file=BACKEND_DIR / ".env",
        extra="ignore",
    )

    environment: Literal["development", "production"] = "production"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    # Unset: the Vite addresses in development, no other origin in production
    cors_origins: list[str] | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    # Larger bodies get 413. File uploads will need their own limit
    max_request_bytes: int = Field(default=1_048_576, gt=0)

    # Secrets have no default: the application refuses to start without them
    jwt_secret: SecretStr = Field(min_length=32)
    db_app_password: SecretStr
    db_auth_password: SecretStr
    db_host: str = "127.0.0.1"
    db_port: int = 5433
    db_name: str = "nexus"

    access_token_minutes: int = Field(default=10, ge=1, le=60)
    refresh_idle_days: int = Field(default=7, ge=1)
    session_max_days: int = Field(default=30, ge=1)

    @field_validator("cors_origins")
    @classmethod
    def exact_origins_only(cls, origins: list[str] | None) -> list[str] | None:
        """Refuse "*" and anything that is not scheme://host[:port]."""
        if any(not ORIGIN.fullmatch(origin) for origin in origins or []):
            raise ValueError("each origin must look like http://host:port")
        return origins

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def allowed_origins(self) -> list[str]:
        if self.cors_origins is not None:
            return self.cors_origins
        return DEVELOPMENT_ORIGINS if self.is_development else []
