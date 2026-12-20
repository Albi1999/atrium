"""The daily report workflow, built as an ADK graph ``Workflow``.

Graph::

               ┌── calendar_scout ──┐
    START ─────┼── inbox_scout ─────┼──> gathered (JoinNode) ──> report_writer
               └── tasks_scout ─────┘

* The scouts run concurrently and only get read-only Workspace tools, so a scheduled run
  can never send, delete or modify anything.
* Each scout writes its digest into session state (``output_key``); the writer reads them
  through instruction templating (``{calendar_digest?}``) and writes ``state["report"]``.
* Recently changed local files are computed in Python (no model call needed) and passed
  in as ``state["files_digest"]`` when the session is created.
* Without Workspace the graph degrades to ``START -> report_writer``.
"""

from __future__ import annotations

from google.adk.agents import LlmAgent
from google.adk.workflow import JoinNode, Workflow

from atrium.agents import prompts
from atrium.config import Settings
from atrium.llm import build_model
from atrium.tools.workspace import REPORT_TOOL_FILTER, build_workspace_toolset

SCOUTS = (
    ("calendar_scout", prompts.CALENDAR_SCOUT, "calendar_digest"),
    ("inbox_scout", prompts.INBOX_SCOUT, "inbox_digest"),
    ("tasks_scout", prompts.TASKS_SCOUT, "tasks_digest"),
)


def build_report_workflow(settings: Settings) -> Workflow:
    model = build_model(settings.effective_report_model)
    writer = LlmAgent(
        name="report_writer",
        model=model,
        instruction=prompts.REPORT_WRITER,
        output_key="report",
    )

    toolset = build_workspace_toolset(settings, tool_filter=REPORT_TOOL_FILTER)
    if toolset is None:
        return Workflow(name="daily_report", edges=[("START", writer)])

    scouts = tuple(
        LlmAgent(name=name, model=model, instruction=instruction, tools=[toolset], output_key=key)
        for name, instruction, key in SCOUTS
    )
    return Workflow(
        name="daily_report",
        edges=[("START", scouts, JoinNode(name="gathered"), writer)],
    )
