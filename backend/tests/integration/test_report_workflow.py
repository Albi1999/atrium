"""The daily report end to end: parallel scouts over MCP, join, writer, export and email."""

import asyncio
import json
from pathlib import Path

import pytest
from testkit.fakes import call, fake_embed, function_responses, has_function_response

from atrium.config import Settings
from atrium.container import Container

pytestmark = pytest.mark.integration

SCOUT_TOOLS = {
    "calendar_scout": ("get_events", {"time_min": "2026-03-16", "time_max": "2026-03-17T12:00"}),
    "inbox_scout": ("search_gmail_messages", {"query": "newer_than:1d -category:promotions"}),
    "tasks_scout": ("list_tasks", {}),
}


def scripted_model(request):
    """Scouts call their tool once and return its output; the writer echoes its inputs."""
    instruction = str(request.config.system_instruction)
    for scout, (tool, args) in SCOUT_TOOLS.items():
        if scout.split("_")[0].capitalize() in instruction and "You write" not in instruction:
            if not has_function_response(request):
                return call(tool, user_google_email="alex.rivera@northwind.example", **args)
            return function_responses(request)[0].response["content"][0]["text"]
    return "# Big ACME day\n\n" + instruction


async def _wait_until_done(container: Container, report_id: int) -> dict:
    for _ in range(300):
        report = container.reports.get_report(report_id)
        if report["status"] != "running":
            return report
        await asyncio.sleep(0.05)
    raise AssertionError("report did not finish")


async def test_report_gathers_every_source_and_is_emailed(
    workspace_settings: Settings, outbox: Path, seed_docs: Path, fake_models
) -> None:
    fake_models(scripted_model)
    settings = workspace_settings.model_copy(update={"report_email_enabled": True})
    container = Container.build(settings, embed=fake_embed)
    try:
        folder = container.knowledge.add_folder(str(seed_docs))
        await container.knowledge.index_folder(folder["id"])

        report = await _wait_until_done(container, container.reports.start("manual"))
    finally:
        await container.stop()

    assert report["status"] == "ready", report["error"]
    assert report["title"] == "Big ACME day"
    content = report["content"]
    # Each scout's MCP output reached the writer through session state.
    assert "ACME rollout readiness review" in content  # calendar
    assert "Q1 budget review moved to Wednesday" in content  # inbox (recent, not promo)
    assert "This week in AI" not in content  # promotions filtered by the query
    assert "Update cloud cost forecast" in content  # tasks
    assert "acme-rollout.md" in content  # recently indexed local files

    assert Path(report["export_path"]).read_text(encoding="utf-8").startswith("# Big ACME day")
    [email] = [json.loads(line) for line in outbox.read_text().splitlines()]
    assert email["to"] == "alex.rivera@northwind.example"
    assert email["subject"] == "Atrium · Big ACME day"
    assert report["emailed"] == 1


async def test_report_failure_is_recorded(settings: Settings, fake_models) -> None:
    def broken(_):
        raise RuntimeError("provider exploded")

    fake_models(broken)
    container = Container.build(settings, embed=fake_embed)
    try:
        report = await _wait_until_done(container, container.reports.start("scheduled"))
    finally:
        await container.stop()
    assert report["status"] == "error"
    assert "provider exploded" in report["error"]
    assert report["trigger"] == "scheduled"
