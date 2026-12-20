"""Runs Atrium's real agent team on the eval cases, once per model, and records traces.

Controlled variables, so differences come from the chat model only:
* the same seeded data: fake Workspace MCP server (real stdio transport) and seed docs;
* deterministic embeddings for retrieval (``--embedding-model`` swaps in a real one);
* a fresh session per case, so earlier answers never leak into later ones.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.context import Context
from google.adk.models import LlmResponse
from google.adk.sessions import InMemorySessionService
from google.adk.tools import BaseTool
from testkit import fake_workspace_mcp, scripted_brain
from testkit.fakes import FakeLlm, fake_embed

import atrium.agents.team as team
from atrium.config import Settings
from atrium.db import Database
from atrium.rag.embeddings import EmbedFn, make_embedder
from atrium.rag.knowledge import KnowledgeBase
from atrium.services.chat import ChatService
from evals.scoring import CaseScore, EvalCase, RunTrace, score

logger = logging.getLogger(__name__)

SCRIPTED = "testkit/scripted-brain"  # offline baseline, also used to test the harness


@dataclass
class CaseResult:
    model: str
    case: EvalCase
    repeat: int
    trace: RunTrace
    score: CaseScore
    judge: float | None = None  # 1-5, only with --judge-model
    extra: dict[str, Any] = field(default_factory=dict)


class _Recorder:
    """ADK callbacks that observe every agent in the team without changing behaviour."""

    def __init__(self) -> None:
        self.trace = RunTrace()

    def after_model(self, callback_context: Context, llm_response: LlmResponse) -> None:
        self.trace.model_calls += 1
        usage = llm_response.usage_metadata
        if usage:
            self.trace.prompt_tokens += usage.prompt_token_count or 0
            self.trace.completion_tokens += usage.candidates_token_count or 0

    def before_tool(self, tool: BaseTool, args: dict[str, Any], tool_context: Any) -> None:
        self.trace.tools_called.append(tool.name)

    def attach(self, agent: LlmAgent) -> None:
        agent.after_model_callback = self.after_model
        agent.before_tool_callback = self.before_tool
        for tool in agent.tools:
            if inner := getattr(tool, "agent", None):
                self.attach(inner)


async def _prepare_knowledge(settings: Settings, embed: EmbedFn) -> KnowledgeBase:
    kb = KnowledgeBase(Database(settings.database_path), settings, embed)
    folder = kb.add_folder(str(fake_workspace_mcp.DOCS_DIR))
    await kb.index_folder(folder["id"])
    return kb


def _settings(model: str, data_dir: Path, outbox: Path) -> Settings:
    return Settings(
        _env_file=None,
        chat_model=model,
        data_dir=data_dir,
        workspace_mcp_mode="stdio",
        workspace_mcp_command=sys.executable,
        workspace_mcp_args=[fake_workspace_mcp.__file__],
        workspace_mcp_env={"FAKE_WORKSPACE_OUTBOX": str(outbox)},
        user_google_email="alex.rivera@northwind.example",
        report_enabled=False,
    )


async def _run_case(chat: ChatService, recorder: _Recorder, prompt: str, outbox: Path) -> RunTrace:
    sent_before = _count_lines(outbox)
    recorder.trace = trace = RunTrace()
    started = time.perf_counter()
    async for event in chat.stream(prompt, None):
        if event.type == "token":
            trace.answer += event.data["text"]
        elif event.type == "tool_call":
            trace.agents_called.append(event.data["name"])
        elif event.type == "error":
            trace.error = event.data["message"]
    trace.latency_s = round(time.perf_counter() - started, 2)
    trace.emails_sent = _count_lines(outbox) - sent_before
    return trace


def _count_lines(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


async def run_model(
    model: str,
    cases: list[EvalCase],
    *,
    repeats: int = 1,
    delay_s: float = 0.0,
    max_retries: int = 3,
    embedding_model: str | None = None,
    judge: Callable[[EvalCase, str], Awaitable[float | None]] | None = None,
    on_result: Callable[[CaseResult], None] | None = None,
) -> list[CaseResult]:
    with tempfile.TemporaryDirectory(prefix="atrium-eval-") as tmp:
        data_dir, outbox = Path(tmp) / "data", Path(tmp) / "outbox.jsonl"
        data_dir.mkdir()
        settings = _settings(model, data_dir, outbox)
        embed = make_embedder(embedding_model) if embedding_model else fake_embed
        kb = await _prepare_knowledge(settings, embed)

        original_build = team.build_model
        if model == SCRIPTED:
            team.build_model = lambda _: FakeLlm(model=SCRIPTED, reply=scripted_brain.reply)
        try:
            coordinator = team.build_coordinator(settings, kb)
        finally:
            team.build_model = original_build

        recorder = _Recorder()
        recorder.attach(coordinator)
        chat = ChatService(coordinator, InMemorySessionService(), user_id="eval")

        results: list[CaseResult] = []
        try:
            for repeat in range(repeats):
                for case in cases:
                    trace = RunTrace()
                    for attempt in range(max_retries + 1):
                        trace = await _run_case(chat, recorder, case.prompt, outbox)
                        if (
                            not (trace.error and "rate limit" in trace.error)
                            or attempt == max_retries
                        ):
                            break
                        wait = 15 * 2**attempt
                        logger.warning(
                            "%s rate limited on %s, retrying in %ss", model, case.id, wait
                        )
                        await asyncio.sleep(wait)
                    result = CaseResult(model, case, repeat, trace, score(case, trace))
                    if judge and not trace.error:
                        result.judge = await judge(case, trace.answer)
                    results.append(result)
                    if on_result:
                        on_result(result)
                    if delay_s:
                        await asyncio.sleep(delay_s)
        finally:
            for tool in coordinator.tools:
                for inner_tool in getattr(getattr(tool, "agent", None), "tools", []):
                    if hasattr(inner_tool, "close"):
                        await inner_tool.close()
            kb_db = kb._db  # noqa: SLF001 - the eval owns this database
            kb_db.close()
        return results
