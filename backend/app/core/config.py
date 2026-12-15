"""Application settings, read from environment variables and backend/.env."""

from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Each field maps to a NEXUS_ variable. Defaults are the safe choice."""

    model_config = SettingsConfigDict(env_prefix="NEXUS_", env_file=BACKEND_DIR / ".env")

    environment: Literal["development", "production"] = "production"
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
