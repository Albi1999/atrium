"""Multi-agent wiring: delegation through AgentTool and the report graph topology."""

from pathlib import Path

from google.adk.models import Gemini, LlmRequest
from google.adk.models.lite_llm import LiteLlm
from google.adk.sessions import InMemorySessionService
from google.adk.tools.agent_tool import AgentTool
from google.adk.workflow import JoinNode
from google.genai import types
from testkit.fakes import FakeLlm, has_function_response

from atrium.agents.report import build_report_workflow
from atrium.agents.team import build_coordinator
from atrium.config import Settings
from atrium.rag.knowledge import KnowledgeBase
from atrium.services.chat import ChatService


def test_coordinator_exposes_specialists_as_tools(settings: Settings, knowledge) -> None:
    coordinator = build_coordinator(settings, knowledge)
    assert [t.agent.name for t in coordinator.tools if isinstance(t, AgentTool)] == ["files_agent"]
    assert isinstance(coordinator.model, Gemini)

    ollama = build_coordinator(
        settings.model_copy(update={"chat_model": "ollama_chat/llama3.1"}), knowledge
    )
    assert isinstance(ollama.model, LiteLlm)

    with_workspace = settings.model_copy(update={"workspace_mcp_mode": "http"})
    coordinator = build_coordinator(with_workspace, knowledge)
    assert [t.agent.name for t in coordinator.tools] == ["workspace_agent", "files_agent"]


def test_report_graph_fans_out_scouts_then_joins(settings: Settings) -> None:
    offline = build_report_workflow(settings)
    assert [n.name for n in offline.graph.nodes if n.name != "__START__"] == ["report_writer"]

    online = build_report_workflow(settings.model_copy(update={"workspace_mcp_mode": "http"}))
    names = {n.name for n in online.graph.nodes}
    assert {"calendar_scout", "inbox_scout", "tasks_scout", "gathered", "report_writer"} <= names
    assert any(isinstance(n, JoinNode) for n in online.graph.nodes)


async def test_coordinator_delegates_to_files_agent(
    settings: Settings, knowledge: KnowledgeBase, docs_folder: Path, monkeypatch
) -> None:
    folder = knowledge.add_folder(str(docs_folder))
    await knowledge.index_folder(folder["id"])

    def coordinator_reply(request: LlmRequest):
        if not has_function_response(request):
            return types.Part.from_function_call(
                name="files_agent", args={"request": "What is the ACME budget?"}
            )
        return "According to acme.md the budget is 40k EUR."

    def files_reply(request: LlmRequest):
        if not has_function_response(request):
            return types.Part.from_function_call(
                name="search_knowledge", args={"query": "ACME budget"}
            )
        return "acme.md says: Budget approved: 40k EUR."

    def build(_: str) -> FakeLlm:
        return FakeLlm(reply=lambda r: None)

    monkeypatch.setattr("atrium.agents.team.build_model", build)
    coordinator = build_coordinator(settings, knowledge)
    coordinator.model = FakeLlm(reply=coordinator_reply)
    coordinator.tools[0].agent.model = FakeLlm(reply=files_reply)

    chat = ChatService(coordinator, InMemorySessionService(), user_id="tester")
    events = [e async for e in chat.stream("How big is the ACME budget?", None)]

    calls = [e.data["name"] for e in events if e.type == "tool_call"]
    answer = "".join(e.data["text"] for e in events if e.type == "token")
    assert calls == ["files_agent"]
    assert "40k EUR" in answer
