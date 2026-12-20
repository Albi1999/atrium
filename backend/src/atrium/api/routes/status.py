"""Health and configuration status, used by the UI to guide first-time setup."""

from __future__ import annotations

import asyncio
import os

from fastapi import APIRouter, Depends, HTTPException

from atrium import __version__
from atrium.api.deps import get_container
from atrium.container import Container
from atrium.llm import PROVIDER_KEYS, is_local, provider_of
from atrium.services.scheduler import next_run

router = APIRouter(tags=["status"])


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": __version__}


def _model_status(model: str) -> dict:
    provider = provider_of(model)
    key = PROVIDER_KEYS.get(provider)
    return {
        "model": model,
        "provider": provider,
        "local": is_local(model),
        "api_key_env": key,
        "configured": is_local(model) or key is None or bool(os.environ.get(key)),
    }


@router.get("/status")
async def status(c: Container = Depends(get_container)) -> dict:
    s = c.settings
    workspace: dict = {"mode": s.workspace_mcp_mode, "connected": False, "tools": 0}
    if c.workspace.enabled:
        try:
            tools = await asyncio.wait_for(c.workspace.list_tool_names(), timeout=20)
            workspace.update(connected=True, tools=len(tools))
        except Exception as exc:
            workspace["error"] = str(exc)[:300] or exc.__class__.__name__

    folders = c.knowledge.list_folders()
    return {
        "version": __version__,
        "chat_model": _model_status(s.chat_model),
        "embedding_model": _model_status(s.embedding_model),
        "workspace": workspace,
        "knowledge": {
            "folders": len(folders),
            "files": sum(f["file_count"] for f in folders),
            "chunks": sum(f["chunk_count"] for f in folders),
        },
        "report": {
            "enabled": s.report_enabled,
            "time": s.report_time,
            "timezone": s.timezone,
            "email": s.report_email_enabled,
            "export_dir": str(s.resolved_export_dir),
            "next_run": next_run(c.scheduler),
        },
    }


@router.post("/workspace/connect")
async def connect_workspace(c: Container = Depends(get_container)) -> dict:
    """Start the Google sign-in flow; the browser is sent back to workspace-mcp."""
    if not c.workspace.enabled:
        raise HTTPException(409, "Google Workspace is disabled: set WORKSPACE_MCP_MODE in .env")
    try:
        return await asyncio.wait_for(c.workspace.start_auth(), timeout=30)
    except Exception as exc:
        raise HTTPException(502, f"Could not start Google sign-in: {exc}") from exc
