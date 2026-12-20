"""Google Workspace integration through the open-source `workspace-mcp` server.

Two access paths are exposed:

* :func:`build_workspace_toolset` gives agents an ADK ``McpToolset`` so the model can
  decide which Gmail / Calendar / Drive / Docs / Tasks tools to call.
* :class:`WorkspaceClient` calls MCP tools directly from Python for deterministic actions
  (health checks, sending the daily report by email) where no model reasoning is needed.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from google.adk.tools.mcp_tool import (
    McpToolset,
    StdioConnectionParams,
    StreamableHTTPConnectionParams,
)
from google.adk.tools.mcp_tool.mcp_session_manager import MCPSessionManager
from mcp import StdioServerParameters

from atrium.config import Settings

logger = logging.getLogger(__name__)

# Read-oriented tools the report pipeline is allowed to use. Keeping the report agents
# read-only means a scheduled job can never send, delete or modify anything on its own.
REPORT_TOOL_FILTER = [
    "get_events",
    "list_calendars",
    "search_gmail_messages",
    "get_gmail_messages_content_batch",
    "get_gmail_message_content",
    "list_tasks",
    "list_task_lists",
    "search_drive_files",
]


def _connection_params(
    settings: Settings,
) -> StdioConnectionParams | StreamableHTTPConnectionParams:
    if settings.workspace_mcp_mode == "http":
        return StreamableHTTPConnectionParams(url=settings.workspace_mcp_url, timeout=30.0)
    if settings.workspace_mcp_mode == "stdio":
        # The MCP stdio client only forwards a minimal environment to the child process,
        # so the OAuth configuration must be passed explicitly.
        env = {"OAUTHLIB_INSECURE_TRANSPORT": "1", **settings.workspace_mcp_env}
        if settings.user_google_email:
            env["USER_GOOGLE_EMAIL"] = settings.user_google_email
        if settings.google_oauth_client_id:
            env["GOOGLE_OAUTH_CLIENT_ID"] = settings.google_oauth_client_id
        if settings.google_oauth_client_secret:
            env["GOOGLE_OAUTH_CLIENT_SECRET"] = (
                settings.google_oauth_client_secret.get_secret_value()
            )
        return StdioConnectionParams(
            server_params=StdioServerParameters(
                command=settings.workspace_mcp_command,
                args=settings.workspace_mcp_args,
                env=env,
            ),
            timeout=60.0,
        )
    raise RuntimeError("Google Workspace MCP is disabled (WORKSPACE_MCP_MODE=disabled)")


def build_workspace_toolset(
    settings: Settings, tool_filter: list[str] | None = None
) -> McpToolset | None:
    """Return an ADK toolset backed by workspace-mcp, or ``None`` when it is disabled."""
    if not settings.workspace_enabled:
        return None
    return McpToolset(
        connection_params=_connection_params(settings),
        tool_filter=tool_filter,
        tool_list_cache_ttl_seconds=300,
    )


_AUTH_URL = re.compile(r"https://accounts\.google\.com/[^\s)\]>\"']+")


class WorkspaceClient:
    """Thin direct MCP client for calls that should not go through a model."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._manager = (
            MCPSessionManager(connection_params=_connection_params(settings))
            if settings.workspace_enabled
            else None
        )
        self._schemas: dict[str, dict[str, Any]] = {}

    @property
    def enabled(self) -> bool:
        return self._manager is not None

    async def list_tool_names(self) -> list[str]:
        if not self._manager:
            return []
        session = await self._manager.create_session()
        result = await session.list_tools()
        self._schemas = {tool.name: tool.input_schema or {} for tool in result.tools}
        return sorted(self._schemas)

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        """Call a tool and return its text output.

        ``user_google_email`` is injected automatically when the server expects it
        (workspace-mcp single-user mode).
        """
        if not self._manager:
            raise RuntimeError("Google Workspace MCP is disabled")
        if not self._schemas:
            await self.list_tool_names()
        properties = self._schemas.get(name, {}).get("properties", {})
        if "user_google_email" in properties and self._settings.user_google_email:
            arguments = {"user_google_email": self._settings.user_google_email, **arguments}

        session = await self._manager.create_session()
        result = await session.call_tool(name, arguments)
        text = "\n".join(
            part.text for part in result.content if getattr(part, "type", "") == "text"
        )
        if result.is_error:
            raise RuntimeError(f"{name} failed: {text}")
        return text

    async def send_email(self, to: str, subject: str, body: str) -> str:
        return await self.call_tool(
            "send_gmail_message", {"to": to, "subject": subject, "body": body}
        )

    async def start_auth(self) -> dict[str, str | None]:
        """Start Google's OAuth flow from this long-lived MCP process, if it is needed.

        In stdio mode workspace-mcp receives the OAuth redirect on a small HTTP listener
        that lives inside the process which started the flow. Agent tool calls run in
        short-lived processes, so their links stop working once the chat turn ends; this
        client's process stays up, so a flow started here can complete.

        A harmless read-only call is enough: without credentials workspace-mcp starts the
        flow itself and answers with the authorization link. That works with every tool
        tier, and an answer without a link means the account is already connected.
        """
        try:
            text = await self.call_tool("list_calendars", {})
        except RuntimeError as exc:  # some versions report "authorization needed" as an error
            text = str(exc)
        match = _AUTH_URL.search(text)
        if match:
            return {"url": match.group(0).rstrip(").,"), "message": text}
        return {"url": None, "message": "Your Google account is already connected."}

    async def close(self) -> None:
        if self._manager:
            await self._manager.close()
