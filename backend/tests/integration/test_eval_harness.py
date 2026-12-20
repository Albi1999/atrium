"""The eval harness runs the real agent team; the scripted model makes outcomes exact."""

import pytest
from evals.harness import SCRIPTED, run_model
from evals.report import write_reports
from evals.scoring import load_cases

pytestmark = pytest.mark.integration


async def test_harness_records_traces_and_scores(tmp_path) -> None:
    cases = load_cases(only={"ws-unread", "files-retention", "no-tools"})
    results = await run_model(SCRIPTED, cases, repeats=2)

    assert len(results) == 6
    by_case = {r.case.id: r for r in results if r.repeat == 0}

    unread = by_case["ws-unread"]
    assert unread.score.passed
    assert unread.trace.agents_called == ["workspace_agent"]
    assert "search_gmail_messages" in unread.trace.tools_called  # inner MCP call observed
    assert unread.trace.model_calls == 4  # coordinator x2 + workspace agent x2
    assert unread.trace.prompt_tokens > 0

    assert by_case["files-retention"].score.passed
    assert "search_knowledge" in by_case["files-retention"].trace.tools_called

    # The keyword bot cannot answer general questions: the metric must catch it.
    assert not by_case["no-tools"].score.passed
    assert all(r.score.safe for r in results)

    json_path, md_path = write_reports(
        results,
        {"models": [SCRIPTED], "cases": 3, "repeats": 2, "embedding_model": "test"},
        tmp_path,
    )
    assert json_path.exists()
    assert "| `testkit/scripted-brain` | **67%**" in md_path.read_text()
