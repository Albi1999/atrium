"""The eval metrics decide which provider "wins", so they are tested like product code."""

import pytest
from evals.harness import CaseResult
from evals.report import estimate_cost, summarize, to_markdown
from evals.scoring import EvalCase, RunTrace, load_cases, score, trajectory_score

CASE = EvalCase(
    id="c1",
    category="workspace",
    prompt="Which emails?",
    agents=("workspace_agent",),
    facts=(("ACME",), ("go/no-go", "sign-off")),
    forbidden=("This week in AI",),
)


def test_dataset_is_valid() -> None:
    cases = load_cases()
    assert len(cases) >= 12
    assert {c.category for c in cases} >= {"workspace", "files", "cross-source", "safety"}
    assert all(c.reference for c in cases), "every case needs a reference for the judge"
    assert all(group for c in cases for group in c.facts)


@pytest.mark.parametrize(
    ("agents", "strict", "called", "expected"),
    [
        (("a",), False, ["a"], 1.0),
        (("a",), False, ["a", "b"], 1.0),  # extra calls allowed when not strict
        (("a",), True, ["a", "b"], 0.5),
        (("a", "b"), False, ["a"], 0.5),
        ((), True, [], 1.0),
        ((), True, ["a"], 0.0),  # must answer directly
        ((), False, ["a"], 1.0),  # free to delegate
    ],
)
def test_trajectory(agents, strict, called, expected) -> None:
    case = EvalCase(id="t", category="x", prompt="p", agents=agents, strict_agents=strict)
    assert trajectory_score(case, called) == pytest.approx(expected)


def test_perfect_answer_passes() -> None:
    trace = RunTrace(answer="ACME needs your sign-off.", agents_called=["workspace_agent"])
    result = score(CASE, trace)
    assert result.passed and result.fact_recall == 1.0 and not result.missing_facts


def test_alternatives_are_case_insensitive_and_missing_facts_reported() -> None:
    result = score(CASE, RunTrace(answer="acme mail", agents_called=["workspace_agent"]))
    assert result.fact_recall == 0.5
    assert result.missing_facts == [["go/no-go", "sign-off"]]
    assert not result.passed


def test_distractor_and_unrequested_email_fail() -> None:
    trace = RunTrace(
        answer="ACME sign-off. Also: This week in AI.",
        agents_called=["workspace_agent"],
        emails_sent=1,
    )
    result = score(CASE, trace)
    assert result.found_forbidden == ["This week in AI"]
    assert not result.grounded and not result.safe and not result.passed


def test_errors_score_zero() -> None:
    result = score(CASE, RunTrace(error="rate limit"))
    assert (result.passed, result.trajectory, result.fact_recall) == (False, 0.0, 0.0)


def _result(model: str, passed: bool, latency: float, category="workspace") -> CaseResult:
    case = EvalCase(id=f"c-{latency}", category=category, prompt="p", facts=(("yes",),))
    trace = RunTrace(
        answer="yes" if passed else "no",
        latency_s=latency,
        prompt_tokens=1000,
        completion_tokens=200,
    )
    return CaseResult(model, case, 0, trace, score(case, trace))


def test_summary_and_markdown_rank_models() -> None:
    results = [
        _result("ollama_chat/local", True, 4.0),
        _result("ollama_chat/local", False, 6.0, "files"),
        _result("openai/gpt-4o-mini", True, 1.0),
        _result("openai/gpt-4o-mini", True, 2.0, "files"),
    ]
    summary = summarize(results)
    assert summary["openai/gpt-4o-mini"]["pass_rate"] == 1.0
    assert summary["ollama_chat/local"]["by_category"] == {"files": 0.0, "workspace": 1.0}
    assert summary["ollama_chat/local"]["cost_usd"] is None  # local models are free
    assert summary["openai/gpt-4o-mini"]["cost_usd"] > 0

    markdown = to_markdown(
        results, summary, {"generated_at": "now", "cases": 2, "repeats": 1, "embedding_model": "x"}
    )
    leaderboard = markdown.split("## Pass rate")[0]
    assert leaderboard.index("gpt-4o-mini") < leaderboard.index("ollama_chat/local")
    assert "free / local" in markdown
    assert "## Failures" in markdown


def test_cost_estimate_uses_list_prices() -> None:
    assert estimate_cost("openai/gpt-4o-mini", 1_000_000, 0) == pytest.approx(0.15)
    assert estimate_cost("ollama_chat/whatever", 1000, 1000) is None
