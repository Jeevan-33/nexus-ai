"""Application settings, read from environment variables and backend/.env."""

import ipaddress
import re
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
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
    # Larger bodies get 413. Dataset uploads have their own, larger limit below
    max_request_bytes: int = Field(default=1_048_576, gt=0)

    # Dataset uploads. Together these bound the memory and time one file can use
    upload_max_bytes: int = Field(default=10 * 1024 * 1024, gt=0)
    upload_max_rows: int = Field(default=100_000, gt=0)
    upload_max_columns: int = Field(default=50, gt=0)
    # Unset: the operating system's temporary folder
    upload_temp_dir: Path | None = None
    uploads_per_hour: int = Field(default=30, gt=0)
    # Imports running at once in one server process, which bounds their total memory
    concurrent_imports: int = Field(default=2, gt=0)

    # Model training. It runs inside the request, so both are kept small
    trainings_per_hour: int = Field(default=20, gt=0)
    concurrent_trainings: int = Field(default=1, gt=0)

    # The knowledge assistant. Only models on the allow lists can be configured, so a
    # hosted ("cloud") model cannot be selected by mistake
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "llama3.2:3b"
    embedding_model: str = "nomic-embed-text"
    allowed_llm_models: list[str] = ["llama3.2:3b", "qwen2.5:1.5b", "mistral:7b"]
    allowed_embedding_models: list[str] = ["nomic-embed-text", "all-minilm", "mxbai-embed-large"]
    llm_context_tokens: int = Field(default=4096, ge=2048, le=32768)
    llm_answer_tokens: int = Field(default=500, ge=64, le=2048)
    llm_timeout_seconds: int = Field(default=180, gt=0)
    # How long Ollama keeps a model in memory after use. Loading one can take a minute
    llm_keep_alive: str = Field(default="30m", pattern=r"^\d{1,4}[smh]$")
    # Load both models when the server starts, so the first question is not the slow one
    warm_up_models: bool = True
    retrieval_top_k: int = Field(default=5, ge=1, le=20)
    # Cosine similarity below this is not treated as relevant
    retrieval_min_similarity: float = Field(default=0.55, ge=0, le=1)
    document_max_pages: int = Field(default=200, gt=0)
    document_max_characters: int = Field(default=1_000_000, gt=0)
    pdf_timeout_seconds: int = Field(default=30, gt=0)
    questions_per_hour: int = Field(default=60, gt=0)
    # Answers being generated at once. A small GPU can do one
    concurrent_generations: int = Field(default=1, gt=0)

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

    @field_validator("ollama_url")
    @classmethod
    def local_ollama_only(cls, url: str) -> str:
        """Business text is sent here, so it must be this machine or a private network."""
        parts = urlsplit(url)
        host = parts.hostname or ""
        try:
            private = ipaddress.ip_address(host).is_private
        except ValueError:
            private = host in ("localhost", "host.docker.internal", "ollama")
        if parts.scheme not in ("http", "https") or not private or parts.username:
            raise ValueError("must be an Ollama address on this machine or a private network")
        return url.rstrip("/")

    @model_validator(mode="after")
    def allowed_models_only(self) -> "Settings":
        for name, allowed in (
            (self.llm_model, self.allowed_llm_models),
            (self.embedding_model, self.allowed_embedding_models),
        ):
            if name not in allowed or "cloud" in name.lower():
                raise ValueError(f"model '{name}' is not on the list of allowed local models")
        return self

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def allowed_origins(self) -> list[str]:
        if self.cors_origins is not None:
            return self.cors_origins
        return DEVELOPMENT_ORIGINS if self.is_development else []
