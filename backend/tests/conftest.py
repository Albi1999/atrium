"""Shared fixtures. The whole suite runs offline: models, embeddings and Google Workspace
are replaced by the deterministic doubles in ``testkit``."""

from __future__ import annotations

import os

# LiteLLM loads the nearest .env on import unless told otherwise. Tests must never see the
# developer's real configuration or keys, so this is set before anything imports it.
os.environ["LITELLM_MODE"] = "PRODUCTION"

import shutil
import sys
from collections.abc import Callable, Iterator
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from google.adk.models import LlmRequest
from testkit import fake_workspace_mcp
from testkit.fakes import FakeLlm, Reply, fake_embed

from atrium.api.app import create_app
from atrium.config import Settings
from atrium.container import Container
from atrium.db import Database
from atrium.rag.knowledge import KnowledgeBase

FAKE_TODAY = date(2026, 3, 16)  # a Monday, so relative seed dates are stable


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    return Settings(
        _env_file=None,
        data_dir=data_dir,
        workspace_mcp_mode="disabled",
        report_enabled=False,
        timezone="UTC",
    )


@pytest.fixture
def outbox(tmp_path: Path) -> Path:
    return tmp_path / "outbox.jsonl"


@pytest.fixture
def workspace_settings(settings: Settings, outbox: Path) -> Settings:
    """Settings pointing Atrium at the fake Workspace MCP server over a real stdio transport."""
    return settings.model_copy(
        update={
            "workspace_mcp_mode": "stdio",
            "workspace_mcp_command": sys.executable,
            "workspace_mcp_args": [fake_workspace_mcp.__file__],
            "workspace_mcp_env": {
                "FAKE_WORKSPACE_TODAY": FAKE_TODAY.isoformat(),
                "FAKE_WORKSPACE_OUTBOX": str(outbox),
            },
            "user_google_email": "alex.rivera@northwind.example",
        }
    )


@pytest.fixture
def knowledge(settings: Settings) -> KnowledgeBase:
    return KnowledgeBase(Database(settings.database_path), settings, fake_embed)


@pytest.fixture
def docs_folder(tmp_path: Path) -> Path:
    """A tiny folder with one relevant file, one distractor and files that must be skipped."""
    folder = tmp_path / "docs"
    (folder / "projects").mkdir(parents=True)
    (folder / "projects" / "acme.md").write_text(
        "# ACME onboarding\n\nThe ACME kickoff meeting is on Monday. Budget approved: 40k EUR.",
        encoding="utf-8",
    )
    (folder / "recipes.txt").write_text(
        "Pasta carbonara needs eggs, pecorino, guanciale and black pepper.", encoding="utf-8"
    )
    (folder / "node_modules").mkdir()
    (folder / "node_modules" / "ignored.js").write_text("console.log('skip')", encoding="utf-8")
    (folder / "image.png").write_bytes(b"\x89PNG")
    return folder


@pytest.fixture
def seed_docs(tmp_path: Path) -> Path:
    """A copy of the Northwind Labs seed documents used by evals and e2e tests."""
    target = tmp_path / "northwind-docs"
    shutil.copytree(fake_workspace_mcp.DOCS_DIR, target)
    return target


@pytest.fixture
def fake_models(monkeypatch: pytest.MonkeyPatch) -> Callable[[Reply], None]:
    """Replace every agent model with FakeLlm. Call the fixture to change the reply."""
    state: dict[str, Reply] = {"reply": lambda _: "Hello from the fake model."}

    def build(_: str) -> FakeLlm:
        return FakeLlm(reply=lambda request: state["reply"](request))

    monkeypatch.setattr("atrium.agents.team.build_model", build)
    monkeypatch.setattr("atrium.agents.report.build_model", build)

    def set_reply(reply: Callable[[LlmRequest], object]) -> None:
        state["reply"] = reply

    return set_reply


@pytest.fixture
def client(settings: Settings, fake_models) -> Iterator[TestClient]:
    container = Container.build(settings, embed=fake_embed)
    with TestClient(create_app(settings, container)) as test_client:
        yield test_client
