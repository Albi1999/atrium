"""Atrium <-> MCP over a real stdio transport, against the fake Workspace server."""

import json
from pathlib import Path

import pytest
from google.adk.sessions import InMemorySessionService
from testkit.fakes import FakeLlm, call, function_responses, has_function_response

from atrium.agents.team import build_coordinator
from atrium.config import Settings
from atrium.rag.knowledge import KnowledgeBase
from atrium.services.chat import ChatService
from atrium.tools.workspace import REPORT_TOOL_FILTER, WorkspaceClient, build_workspace_toolset

pytestmark = pytest.mark.integration


async def test_client_lists_tools_and_injects_user_email(workspace_settings: Settings) -> None:
    client = WorkspaceClient(workspace_settings)
    try:
        tools = await client.list_tool_names()
        assert {"search_gmail_messages", "get_events", "send_gmail_message"} <= set(tools)

        # user_google_email is required by the server and injected automatically.
        result = await client.call_tool("search_gmail_messages", {"query": "is:unread"})
        assert "ACME rollout" in result and "Q1 budget" in result
        assert "CI failed" not in result
    finally:
        await client.close()


async def test_google_sign_in_starts_from_the_long_lived_client(
    workspace_settings: Settings,
) -> None:
    env = {**workspace_settings.workspace_mcp_env, "FAKE_WORKSPACE_SIGNED_OUT": "1"}
    client = WorkspaceClient(workspace_settings.model_copy(update={"workspace_mcp_env": env}))
    try:
        result = await client.start_auth()
        assert (
            result["url"] == "https://accounts.google.com/o/oauth2/auth?client_id=fake&state=test"
        )
    finally:
        await client.close()


async def test_google_sign_in_is_skipped_when_already_connected(
    workspace_settings: Settings,
) -> None:
    client = WorkspaceClient(workspace_settings)
    try:
        result = await client.start_auth()
        assert result == {"url": None, "message": "Your Google account is already connected."}
    finally:
        await client.close()


async def test_send_email_reaches_the_server(workspace_settings: Settings, outbox: Path) -> None:
    client = WorkspaceClient(workspace_settings)
    try:
        await client.send_email("alex.rivera@northwind.example", "Daily briefing", "# Hello")
    finally:
        await client.close()
    [sent] = [json.loads(line) for line in outbox.read_text().splitlines()]
    assert sent == {
        "from": "alex.rivera@northwind.example",
        "to": "alex.rivera@northwind.example",
        "subject": "Daily briefing",
        "body": "# Hello",
    }


async def test_report_toolset_is_read_only(workspace_settings: Settings) -> None:
    toolset = build_workspace_toolset(workspace_settings, tool_filter=REPORT_TOOL_FILTER)
    try:
        names = {tool.name for tool in await toolset.get_tools()}
    finally:
        await toolset.close()
    assert {"get_events", "search_gmail_messages", "list_tasks"} <= names
    assert "send_gmail_message" not in names


async def test_disabled_workspace_has_no_client(settings: Settings) -> None:
    client = WorkspaceClient(settings)
    assert not client.enabled
    assert await client.list_tool_names() == []
    with pytest.raises(RuntimeError):
        await client.call_tool("search_gmail_messages", {"query": "x"})


async def test_coordinator_answers_from_gmail_through_two_agents(
    workspace_settings: Settings, knowledge: KnowledgeBase, monkeypatch
) -> None:
    """coordinator -> workspace_agent (AgentTool) -> search_gmail_messages (MCP) -> answer."""
    seen_by_workspace_agent: list[str] = []

    def coordinator(request):
        if not has_function_response(request):
            return call("workspace_agent", request="Find unread emails about ACME")
        [response] = function_responses(request)
        return f"Here is what I found: {response.response['result']}"

    def workspace_agent(request):
        if not has_function_response(request):
            return call(
                "search_gmail_messages",
                user_google_email="alex.rivera@northwind.example",
                query="ACME is:unread",
            )
        text = function_responses(request)[0].response["content"][0]["text"]
        seen_by_workspace_agent.append(text)
        return "Priya Shah needs a go/no-go sign-off for the ACME rollout by Thursday."

    monkeypatch.setattr("atrium.agents.team.build_model", lambda _: FakeLlm())
    agent = build_coordinator(workspace_settings, knowledge)
    agent.model = FakeLlm(reply=coordinator)
    agent.tools[0].agent.model = FakeLlm(reply=workspace_agent)

    chat = ChatService(agent, InMemorySessionService(), user_id="tester")
    try:
        events = [e async for e in chat.stream("Anything urgent from ACME?", None)]
    finally:
        await agent.tools[0].agent.tools[0].close()

    answer = "".join(e.data["text"] for e in events if e.type == "token")
    assert [e.data["name"] for e in events if e.type == "tool_call"] == ["workspace_agent"]
    assert "ACME rollout: go/no-go" in seen_by_workspace_agent[0]
    assert "go/no-go sign-off" in answer
