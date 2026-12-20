"""The interactive agent team: a coordinator that delegates to specialist agents.

Architecture::

    atrium (coordinator, LlmAgent)
      ├── AgentTool(workspace_agent)  -> Gmail / Calendar / Drive / Docs / Tasks via MCP
      └── AgentTool(files_agent)      -> RAG + read-only tools over the user's local folders

Specialists are wrapped as tools (``AgentTool``) rather than sub-agents with transfer:
the coordinator keeps control of the conversation, can call several specialists in one
turn and merges their answers, which suits cross-source questions.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from google.adk.agents import LlmAgent
from google.adk.agents.readonly_context import ReadonlyContext
from google.adk.tools.agent_tool import AgentTool

from atrium.agents import prompts
from atrium.config import Settings
from atrium.llm import build_model
from atrium.rag.knowledge import KnowledgeBase
from atrium.tools.files import build_file_tools
from atrium.tools.workspace import build_workspace_toolset


def _clock(settings: Settings) -> dict[str, str]:
    now = datetime.now(ZoneInfo(settings.timezone))
    return {"now": now.strftime("%A %d %B %Y, %H:%M"), "timezone": settings.timezone}


def _provider(template: str, settings: Settings, **extra: str) -> Callable[[ReadonlyContext], str]:
    """Build an instruction provider that fills in the current time on every turn."""

    def provide(_: ReadonlyContext) -> str:
        return template.format(**_clock(settings), **extra)

    return provide


def build_workspace_agent(settings: Settings) -> LlmAgent | None:
    toolset = build_workspace_toolset(settings)
    if toolset is None:
        return None
    return LlmAgent(
        name="workspace_agent",
        description=(
            "Reads and acts on the user's Google Workspace: Gmail, Calendar, Drive, Docs "
            "and Tasks. Use it for anything about emails, meetings, schedule, shared "
            "documents or to-dos."
        ),
        model=build_model(settings.chat_model),
        instruction=_provider(prompts.WORKSPACE, settings),
        tools=[toolset],
    )


def build_files_agent(settings: Settings, kb: KnowledgeBase) -> LlmAgent:
    return LlmAgent(
        name="files_agent",
        description=(
            "Searches and reads the documents, notes and code in the local folders the user "
            "shared with Atrium. Use it for anything about the user's own files."
        ),
        model=build_model(settings.chat_model),
        instruction=prompts.FILES,
        tools=build_file_tools(kb),
    )


def build_coordinator(settings: Settings, kb: KnowledgeBase) -> LlmAgent:
    specialists: list[LlmAgent] = [build_files_agent(settings, kb)]
    workspace = build_workspace_agent(settings)
    if workspace is not None:
        specialists.insert(0, workspace)

    roster = "\n".join(f"- {agent.name}: {agent.description}" for agent in specialists)
    if workspace is None:
        roster += (
            "\n- (Google Workspace is not connected. If asked about email or calendar, "
            "explain that it can be enabled with WORKSPACE_MCP_MODE in the .env file.)"
        )

    return LlmAgent(
        name="atrium",
        description="Coordinator that answers the user by delegating to specialist agents.",
        model=build_model(settings.chat_model),
        instruction=_provider(prompts.COORDINATOR, settings, specialists=roster),
        tools=[AgentTool(agent=agent) for agent in specialists],
    )
