"""Compare model providers on Atrium's agent eval suite.

Examples::

    # offline baseline (no keys needed)
    python -m evals --models testkit/scripted-brain

    # free Gemini tier vs a local model, 3 repeats, pacing requests for free-tier limits
    python -m evals --models gemini/gemini-flash-latest ollama_chat/qwen3:8b --repeats 3 --delay 4

    # with an LLM judge and real embeddings
    python -m evals --models openai/gpt-4o-mini --judge-model gemini/gemini-flash-latest \\
        --embedding-model gemini/gemini-embedding-001
"""

from __future__ import annotations

import argparse
import asyncio
import logging
from pathlib import Path

from dotenv import load_dotenv

from atrium.config import REPO_ROOT
from evals.harness import SCRIPTED, CaseResult, run_model
from evals.judge import make_judge
from evals.report import write_reports
from evals.scoring import load_cases

RESULTS_DIR = Path(__file__).parent / "results"


def _print_progress(result: CaseResult) -> None:
    mark = "PASS" if result.score.passed else "FAIL"
    print(
        f"  [{mark}] {result.case.id:<20} {result.trace.latency_s:>6.1f}s "
        f"agents={result.trace.agents_called} recall={result.score.fact_recall:.0%}"
        + (f" error={result.trace.error[:60]}" if result.trace.error else ""),
        flush=True,
    )


async def _main(args: argparse.Namespace) -> None:
    cases = load_cases(only=set(args.cases) if args.cases else None)
    judge = make_judge(args.judge_model) if args.judge_model else None
    results: list[CaseResult] = []
    for model in args.models:
        print(f"\n▶ {model} · {len(cases)} cases × {args.repeats}", flush=True)
        results += await run_model(
            model,
            cases,
            repeats=args.repeats,
            delay_s=args.delay,
            embedding_model=args.embedding_model,
            judge=judge,
            on_result=_print_progress,
        )
    meta = {
        "models": args.models,
        "cases": len(cases),
        "repeats": args.repeats,
        "embedding_model": args.embedding_model or "deterministic (testkit)",
        "judge_model": args.judge_model,
    }
    json_path, md_path = write_reports(results, meta, args.out)
    print(f"\nResults: {json_path}\nReport:  {md_path}")


def main() -> None:
    load_dotenv(REPO_ROOT / ".env", override=False)
    parser = argparse.ArgumentParser(description="Compare model providers on Atrium's eval suite.")
    parser.add_argument("--models", nargs="+", default=[SCRIPTED], help="LiteLLM model strings")
    parser.add_argument("--repeats", type=int, default=1, help="runs per case, to measure variance")
    parser.add_argument(
        "--delay", type=float, default=0.0, help="seconds between cases (free tiers)"
    )
    parser.add_argument("--cases", nargs="*", help="only run these case ids")
    parser.add_argument("--judge-model", help="optional LLM-as-judge model")
    parser.add_argument("--embedding-model", help="use a real embedding model for retrieval")
    parser.add_argument("--out", type=Path, default=RESULTS_DIR)
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
