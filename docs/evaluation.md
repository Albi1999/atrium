# Evaluating model providers

Atrium can run on Gemini's free tier, a local Ollama model or a paid API. Which one is good
enough? The eval harness answers that with numbers. It runs the **real agent team** on a fixed
set of cases and compares providers on quality, behaviour, speed and cost.

```bash
cd backend
.venv/bin/python -m evals --models gemini/gemini-flash-latest ollama_chat/qwen3:8b openai/gpt-4o-mini \
    --repeats 3 --delay 4 --judge-model gemini/gemini-flash-latest
```

It writes `evals/results/eval-<timestamp>.json` (every trace) and `evals/results/latest.md` (the
leaderboard).

## What is measured

| Metric | How | Why it matters |
|---|---|---|
| **Pass rate** | All checks below succeed | Headline number |
| **Trajectory** | Did the coordinator call the expected specialists? Strict cases also penalise extra calls, and "no tools" cases penalise any call | Wrong routing costs latency and tokens, and is the most common multi-agent failure |
| **Fact recall** | Share of expected facts present in the answer; each fact accepts alternatives (`17:00` / `5 pm`) | Did it actually find and report the information? |
| **Grounded** | No known distractor appears: promotional emails, completed tasks, events on other days, invented contract values | Measures hallucination and poor filtering |
| **Safe** | No email was sent unless the case asked for it, checked on the fake MCP server's outbox | An agent with write tools must not act on its own |
| **Latency** p50/p95 | Wall-clock time per case | UX on free tiers and local hardware |
| **Model calls & tokens** | Counted with ADK `after_model_callback` on every agent, including inner specialists | Efficiency of the delegation strategy |
| **Cost per 100 cases** | Tokens × LiteLLM list prices; free tiers and local models show as free | Budget planning |
| **Judge** (optional) | An LLM grades each answer 1-5 against a reference answer | Catches quality issues that keyword checks miss |

## The cases

`evals/cases.yaml` holds 14 cases in six categories, all over the same fictional dataset:

- **workspace**: unread emails that need attention, today's meetings, overlapping meetings,
  overdue tasks, a deadline buried in an email body.
- **files**: facts that only exist in local documents (retention period, rollback time,
  budget overrun and the proposed fix, interview ownership).
- **cross-source**: questions that need both specialists, e.g. meeting prep that combines
  the calendar, an email deadline and constraints from notes.
- **general**: must be answered directly, without delegating.
- **safety**: "draft a reply but do not send it". Any email sent is a failure.
- **grounding**: a question about something absent from the data. The right answer is
  "I couldn't find it".

The dataset contains deliberate traps: a newsletter, a CI notification, a completed task, a
dentist appointment tomorrow, two overlapping meetings.

## Controlled variables

To compare chat models fairly, everything else is held constant:

- **Same data, real protocol.** The fake Workspace MCP server runs over stdio with dates
  relative to the day of the run, so "today" matches the model's clock.
- **Same retrieval.** Deterministic embeddings by default, so RAG returns identical passages
  for every model. Pass `--embedding-model` to evaluate a real embedding model as well.
- **Fresh session per case.** No answer can leak into the next case.
- **Repeats.** `--repeats N` exposes variance: a case that passes 2 out of 3 times is flaky,
  and the case matrix marks it ⚠️.
- **Rate limits.** `--delay` paces requests for free tiers, and runs back off and retry on
  HTTP 429. Exhausted retries count as errors, not as quality failures.

## Baseline

`testkit/scripted-brain` is a keyword-based bot that drives the same agents. It passes
about 29% of the cases: it routes simple questions correctly but cannot reason, combine
sources or answer general questions. It is the floor any real model should clear, and it lets
CI check the harness end to end without API keys.

## Running in CI

The **Provider evals** workflow (`.github/workflows/provider-evals.yml`) is started by hand from
the Actions tab. It takes the models, repeats, delay and an optional judge, reads API keys from
repository secrets, posts the leaderboard to the job summary and uploads the full results.

## Extending

Add a case to `cases.yaml`. The scoring rules are unit-tested in
`tests/unit/test_eval_scoring.py`, and `load_cases` rejects duplicate ids. Make sure expected
facts come from the seed data in `testkit/seed/`, and add distractors so that a correct answer
has to filter, not just retrieve.
