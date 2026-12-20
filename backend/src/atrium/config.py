"""Application settings, loaded from environment variables and an optional `.env` file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """All runtime configuration for Atrium.

    Every field maps to an upper-case environment variable with the same name
    (e.g. ``chat_model`` -> ``CHAT_MODEL``). See ``.env.example`` for documentation.
    """

    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Models (any LiteLLM model string) -------------------------------------------
    chat_model: str = "gemini/gemini-flash-latest"
    report_model: str | None = None
    embedding_model: str = "gemini/gemini-embedding-001"

    # --- Server ----------------------------------------------------------------------
    host: str = "127.0.0.1"
    port: int = 8765
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:5173", "http://127.0.0.1:5173"]
    )
    data_dir: Path = REPO_ROOT / "data"
    static_dir: Path = REPO_ROOT / "frontend" / "dist"  # built UI, served when present
    user_id: str = "local-user"

    # --- Google Workspace MCP --------------------------------------------------------
    workspace_mcp_mode: Literal["disabled", "http", "stdio"] = "disabled"
    workspace_mcp_url: str = "http://localhost:8000/mcp"
    workspace_mcp_command: str = "uvx"
    workspace_mcp_args: list[str] = Field(
        default_factory=lambda: [
            "workspace-mcp",
            "--tool-tier",
            "core",
            "--tools",
            "gmail",
            "calendar",
            "drive",
            "docs",
            "tasks",
        ]
    )
    workspace_mcp_env: dict[str, str] = Field(default_factory=dict)
    user_google_email: str | None = None
    google_oauth_client_id: str | None = None
    google_oauth_client_secret: SecretStr | None = None

    # --- Daily report ----------------------------------------------------------------
    report_enabled: bool = True
    report_time: str = "07:30"
    timezone: str = "UTC"
    report_email_enabled: bool = False
    report_export_dir: Path | None = None

    # --- Local knowledge (RAG) -------------------------------------------------------
    rag_chunk_size: int = 1200
    rag_chunk_overlap: int = 200
    rag_top_k: int = 6
    rag_max_file_mb: float = 10.0

    @field_validator("chat_model", "report_model", "embedding_model")
    @classmethod
    def _qualify_gemini(cls, value: str | None) -> str | None:
        # A bare "gemini-..." name would otherwise be routed to LiteLLM's default provider.
        if value and "/" not in value and value.startswith("gemini"):
            return f"gemini/{value}"
        return value or None

    @field_validator("report_time")
    @classmethod
    def _validate_time(cls, value: str) -> str:
        hour, _, minute = value.partition(":")
        if not (
            hour.isdigit() and minute.isdigit() and 0 <= int(hour) < 24 and 0 <= int(minute) < 60
        ):
            raise ValueError("REPORT_TIME must be in HH:MM 24h format")
        return value

    @property
    def effective_report_model(self) -> str:
        return self.report_model or self.chat_model

    @property
    def workspace_enabled(self) -> bool:
        return self.workspace_mcp_mode != "disabled"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "atrium.sqlite3"

    @property
    def sessions_db_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.data_dir / 'sessions.sqlite3'}"

    @property
    def resolved_export_dir(self) -> Path:
        return self.report_export_dir or self.data_dir / "reports"


@lru_cache
def get_settings() -> Settings:
    # Export provider keys (GEMINI_API_KEY, OPENAI_API_KEY, ...) from .env into the process
    # environment, where LiteLLM looks for them.
    load_dotenv(REPO_ROOT / ".env", override=False)
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
