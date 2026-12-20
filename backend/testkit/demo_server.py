"""Run the real Atrium backend fully offline, for e2e tests and demos.

Models are replaced by :mod:`testkit.scripted_brain`, embeddings by a deterministic
embedder and Google Workspace by the fake MCP server. Everything else is production code.

    python -m testkit.demo_server --port 8799 --data-dir /tmp/atrium-e2e
"""

from __future__ import annotations

import argparse
import logging
import shutil
import sys
from pathlib import Path

import uvicorn

import atrium.agents.report
import atrium.agents.team
from atrium.api.app import create_app
from atrium.config import Settings
from atrium.container import Container
from testkit import fake_workspace_mcp, scripted_brain
from testkit.fakes import FakeLlm, fake_embed


def build_settings(data_dir: Path, port: int) -> Settings:
    return Settings(
        _env_file=None,
        port=port,
        data_dir=data_dir,
        timezone="UTC",
        report_enabled=True,
        report_email_enabled=True,
        workspace_mcp_mode="stdio",
        workspace_mcp_command=sys.executable,
        workspace_mcp_args=[fake_workspace_mcp.__file__],
        workspace_mcp_env={"FAKE_WORKSPACE_OUTBOX": str(data_dir / "outbox.jsonl")},
        user_google_email="alex.rivera@northwind.example",
        cors_origins=["*"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8799)
    parser.add_argument("--data-dir", type=Path, default=Path("/tmp/atrium-demo"))
    parser.add_argument("--fresh", action="store_true", help="wipe the data directory first")
    args = parser.parse_args()

    if args.fresh and args.data_dir.exists():
        shutil.rmtree(args.data_dir)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.WARNING)

    def model(_: str) -> FakeLlm:
        return FakeLlm(model="scripted-brain", reply=scripted_brain.reply)

    atrium.agents.team.build_model = model
    atrium.agents.report.build_model = model

    settings = build_settings(args.data_dir, args.port)
    container = Container.build(settings, embed=fake_embed)
    uvicorn.run(
        create_app(settings, container), host="127.0.0.1", port=args.port, log_level="warning"
    )


if __name__ == "__main__":
    main()
