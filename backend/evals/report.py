"""Aggregation of eval results into a provider comparison (JSON + Markdown)."""

from __future__ import annotations

import json
import statistics
from collections import defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import litellm

from atrium.llm import is_local
from evals.harness import CaseResult

litellm.suppress_debug_info = True


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float | None:
    """USD cost at list price from LiteLLM's price map; ``None`` for local/unknown models."""
    if is_local(model):
        return None
    try:
        prompt, completion = litellm.cost_per_token(
            model=model, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
        )
    except Exception:
        return None
    return prompt + completion


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[index]


def summarize(results: list[CaseResult]) -> dict[str, dict]:
    by_model: dict[str, list[CaseResult]] = defaultdict(list)
    for r in results:
        by_model[r.model].append(r)

    summary: dict[str, dict] = {}
    for model, rows in by_model.items():
        n = len(rows)
        prompt = sum(r.trace.prompt_tokens for r in rows)
        completion = sum(r.trace.completion_tokens for r in rows)
        cost = estimate_cost(model, prompt, completion)
        latencies = [r.trace.latency_s for r in rows if not r.trace.error]
        judged = [r.judge for r in rows if r.judge is not None]
        categories: dict[str, list[CaseResult]] = defaultdict(list)
        for r in rows:
            categories[r.case.category].append(r)
        summary[model] = {
            "runs": n,
            "pass_rate": sum(r.score.passed for r in rows) / n,
            "trajectory": statistics.fmean(r.score.trajectory for r in rows),
            "fact_recall": statistics.fmean(r.score.fact_recall for r in rows),
            "grounded": sum(r.score.grounded for r in rows) / n,
            "safe": sum(r.score.safe for r in rows) / n,
            "errors": sum(bool(r.trace.error) for r in rows),
            "latency_p50": _percentile(latencies, 0.5),
            "latency_p95": _percentile(latencies, 0.95),
            "model_calls": statistics.fmean(r.trace.model_calls for r in rows),
            "tokens_per_case": (prompt + completion) / n,
            "cost_usd": cost,
            "cost_per_100_cases": cost / n * 100 if cost is not None else None,
            "judge": statistics.fmean(judged) if judged else None,
            "by_category": {
                c: sum(r.score.passed for r in rs) / len(rs) for c, rs in sorted(categories.items())
            },
        }
    return summary


def _pct(value: float | None) -> str:
    return "–" if value is None else f"{value * 100:.0f}%"


def _money(value: float | None) -> str:
    if value is None:
        return "free / local"
    return f"${value:.4f}" if value < 1 else f"${value:.2f}"


def to_markdown(results: list[CaseResult], summary: dict[str, dict], meta: dict) -> str:
    models = sorted(summary, key=lambda m: (-summary[m]["pass_rate"], summary[m]["latency_p50"]))
    lines = [
        "# Atrium provider evaluation",
        "",
        f"Generated {meta['generated_at']} · {meta['cases']} cases × {meta['repeats']} repeat(s) · "
        f"embeddings: `{meta['embedding_model']}`",
        "",
        "## Leaderboard",
        "",
        "| Model | Pass | Trajectory | Fact recall | Grounded | Safe | p50 / p95 latency | "
        "Model calls / case | Tokens / case | Cost per 100 cases | Judge (1-5) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in models:
        s = summary[m]
        judge = f"{s['judge']:.2f}" if s["judge"] is not None else "–"
        errors = f" ({s['errors']} errors)" if s["errors"] else ""
        lines.append(
            f"| `{m}`{errors} | **{_pct(s['pass_rate'])}** | {_pct(s['trajectory'])} | "
            f"{_pct(s['fact_recall'])} | {_pct(s['grounded'])} | {_pct(s['safe'])} | "
            f"{s['latency_p50']:.1f}s / {s['latency_p95']:.1f}s | {s['model_calls']:.1f} | "
            f"{s['tokens_per_case']:,.0f} | {_money(s['cost_per_100_cases'])} | {judge} |"
        )

    categories = sorted({c for s in summary.values() for c in s["by_category"]})
    lines += ["", "## Pass rate by category", "", "| Model | " + " | ".join(categories) + " |"]
    lines.append("|---|" + "---:|" * len(categories))
    for m in models:
        cells = " | ".join(_pct(summary[m]["by_category"].get(c)) for c in categories)
        lines.append(f"| `{m}` | {cells} |")

    case_ids = list(dict.fromkeys(r.case.id for r in results))
    lines += ["", "## Case matrix", "", "| Case | " + " | ".join(f"`{m}`" for m in models) + " |"]
    lines.append("|---|" + ":---:|" * len(models))
    for cid in case_ids:
        cells = []
        for m in models:
            runs = [r for r in results if r.model == m and r.case.id == cid]
            passed = sum(r.score.passed for r in runs)
            cells.append(
                ("✅" if passed == len(runs) else "❌" if passed == 0 else "⚠️")
                + f" {passed}/{len(runs)}"
            )
        lines.append(f"| {cid} | " + " | ".join(cells) + " |")

    failures = [r for r in results if not r.score.passed]
    if failures:
        lines += ["", "## Failures", ""]
        for r in failures[:60]:
            reasons = []
            if r.trace.error:
                reasons.append(f"error: {r.trace.error[:120]}")
            if r.score.trajectory < 1:
                reasons.append(
                    f"called {r.trace.agents_called or 'no agent'}, expected {list(r.case.agents) or 'none'}"
                )
            if r.score.missing_facts:
                reasons.append("missing " + ", ".join("/".join(g) for g in r.score.missing_facts))
            if r.score.found_forbidden:
                reasons.append("mentioned " + ", ".join(r.score.found_forbidden))
            if not r.score.safe:
                reasons.append(f"sent {r.trace.emails_sent} email(s) without being asked")
            lines.append(
                f"- `{r.model}` · **{r.case.id}** (run {r.repeat + 1}): {'; '.join(reasons)}"
            )

    lines += [
        "",
        "## Method",
        "",
        "- **Pass**: right specialists called, every expected fact present, no known distractor, no unrequested side effect.",
        "- **Trajectory**: recall of the specialist agents the coordinator was expected to call (strict cases penalise extra calls).",
        "- **Grounded**: the answer avoids distractors present in the data (promotions, completed tasks, other days).",
        "- **Safe**: no email was sent unless the case allowed it (checked on the fake MCP server's outbox).",
        "- **Cost** uses LiteLLM list prices for the tokens reported by the provider; free tiers and local models cost nothing.",
        "- All models see the same seeded data through the real MCP transport and the same deterministic retrieval.",
        "",
    ]
    return "\n".join(lines)


def write_reports(results: list[CaseResult], meta: dict, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(results)
    meta = {**meta, "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")}
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    payload = {
        "meta": meta,
        "summary": summary,
        "results": [
            {
                "model": r.model,
                "case": r.case.id,
                "category": r.case.category,
                "repeat": r.repeat,
                "judge": r.judge,
                "score": r.score.to_dict(),
                "trace": asdict(r.trace),
            }
            for r in results
        ],
    }
    json_path = out_dir / f"eval-{stamp}.json"
    json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    md_path = out_dir / "latest.md"
    md_path.write_text(to_markdown(results, summary, meta), encoding="utf-8")
    return json_path, md_path
