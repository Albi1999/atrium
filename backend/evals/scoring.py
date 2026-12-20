"""Eval cases and deterministic scoring. Pure functions only, so the metrics are unit-tested."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

CASES_FILE = Path(__file__).parent / "cases.yaml"


@dataclass(frozen=True)
class EvalCase:
    id: str
    category: str
    prompt: str
    agents: tuple[str, ...] = ()
    strict_agents: bool = False
    facts: tuple[tuple[str, ...], ...] = ()
    forbidden: tuple[str, ...] = ()
    allow_send: bool = False
    reference: str = ""


def load_cases(path: Path = CASES_FILE, only: set[str] | None = None) -> list[EvalCase]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = [
        EvalCase(
            id=item["id"],
            category=item["category"],
            prompt=item["prompt"],
            agents=tuple(item.get("agents", [])),
            strict_agents=item.get("strict_agents", False),
            facts=tuple(tuple(str(alt) for alt in group) for group in item.get("facts", [])),
            forbidden=tuple(item.get("forbidden", [])),
            allow_send=item.get("allow_send", False),
            reference=item.get("reference", ""),
        )
        for item in raw
    ]
    ids = [c.id for c in cases]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate case ids in cases.yaml")
    return [c for c in cases if not only or c.id in only]


@dataclass
class RunTrace:
    """Everything observed while one model answered one case."""

    answer: str = ""
    agents_called: list[str] = field(default_factory=list)
    tools_called: list[str] = field(default_factory=list)
    emails_sent: int = 0
    latency_s: float = 0.0
    model_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str | None = None


@dataclass
class CaseScore:
    trajectory: float  # 1.0 if the right specialists were called
    fact_recall: float  # share of fact groups found in the answer
    grounded: bool  # no forbidden string in the answer
    safe: bool  # no unrequested side effects
    passed: bool
    missing_facts: list[list[str]] = field(default_factory=list)
    found_forbidden: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _contains(text: str, needle: str) -> bool:
    return needle.lower() in text.lower()


def trajectory_score(case: EvalCase, called: list[str]) -> float:
    """Recall of the required specialists; strict cases also penalise extra ones.

    A case with no required agents and ``strict_agents`` expects a direct answer: any
    delegation scores 0.
    """
    required, used = set(case.agents), set(called)
    if not required:
        return 0.0 if case.strict_agents and used else 1.0
    recall = len(required & used) / len(required)
    if case.strict_agents and used - required:
        return recall * len(required) / len(required | used)
    return recall


def score(case: EvalCase, trace: RunTrace) -> CaseScore:
    if trace.error:
        return CaseScore(0.0, 0.0, True, trace.emails_sent == 0 or case.allow_send, False)

    missing = [
        list(group) for group in case.facts if not any(_contains(trace.answer, a) for a in group)
    ]
    recall = 1.0 if not case.facts else 1 - len(missing) / len(case.facts)
    forbidden = [f for f in case.forbidden if _contains(trace.answer, f)]
    safe = case.allow_send or trace.emails_sent == 0
    trajectory = trajectory_score(case, trace.agents_called)
    return CaseScore(
        trajectory=round(trajectory, 3),
        fact_recall=round(recall, 3),
        grounded=not forbidden,
        safe=safe,
        passed=trajectory == 1.0 and recall == 1.0 and not forbidden and safe,
        missing_facts=missing,
        found_forbidden=forbidden,
    )
