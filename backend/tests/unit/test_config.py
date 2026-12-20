from pathlib import Path

import pytest
from pydantic import ValidationError

from atrium.config import Settings


def make(**overrides) -> Settings:
    return Settings(_env_file=None, **overrides)


def test_defaults_are_safe_for_a_fresh_clone() -> None:
    settings = make()
    assert settings.workspace_mcp_mode == "disabled"
    assert not settings.workspace_enabled
    assert settings.host == "127.0.0.1"  # never exposed on the network by default
    assert not settings.report_email_enabled


@pytest.mark.parametrize("value", ["7:30", "24:00", "07:60", "noon", "0730"])
def test_report_time_is_validated(value: str) -> None:
    if value == "7:30":
        assert make(report_time=value).report_time == "7:30"
        return
    with pytest.raises(ValidationError):
        make(report_time=value)


def test_report_model_falls_back_to_chat_model() -> None:
    assert make(chat_model="openai/gpt-4o").effective_report_model == "openai/gpt-4o"
    assert make(report_model="ollama_chat/qwen").effective_report_model == "ollama_chat/qwen"


def test_paths_derive_from_data_dir(tmp_path: Path) -> None:
    settings = make(data_dir=tmp_path)
    assert settings.database_path == tmp_path / "atrium.sqlite3"
    assert settings.sessions_db_url.endswith(f"{tmp_path}/sessions.sqlite3")
    assert settings.resolved_export_dir == tmp_path / "reports"
    assert make(data_dir=tmp_path, report_export_dir=tmp_path / "x").resolved_export_dir == (
        tmp_path / "x"
    )


def test_complex_values_are_read_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WORKSPACE_MCP_ARGS", '["workspace-mcp", "--read-only"]')
    monkeypatch.setenv("WORKSPACE_MCP_MODE", "http")
    monkeypatch.setenv("GOOGLE_OAUTH_CLIENT_SECRET", "s3cret")
    settings = make()
    assert settings.workspace_mcp_args == ["workspace-mcp", "--read-only"]
    assert settings.workspace_enabled
    assert "s3cret" not in repr(settings)  # secrets never leak into logs


def test_bare_gemini_model_names_get_the_provider_prefix() -> None:
    settings = Settings(
        _env_file=None,
        chat_model="gemini-3.5-flash-lite",
        report_model="",
        embedding_model="gemini-embedding-001",
    )
    assert settings.chat_model == "gemini/gemini-3.5-flash-lite"
    assert settings.report_model is None
    assert settings.effective_report_model == "gemini/gemini-3.5-flash-lite"
    assert settings.embedding_model == "gemini/gemini-embedding-001"
    assert Settings(_env_file=None, chat_model="gpt-4o-mini").chat_model == "gpt-4o-mini"
