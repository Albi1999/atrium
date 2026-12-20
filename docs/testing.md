# Testing strategy

Agent systems are hard to test because their core component, the model, is
non-deterministic, slow and paid. Atrium separates two questions:

1. **Does the system work?** Wiring, protocols, persistence, streaming, UI, security
   boundaries. This must be deterministic, so it runs offline in CI on every push.
2. **How good is a model at driving it?** That is a measurement, not a pass/fail test. It is
   answered by the [evaluation harness](evaluation.md).

For the first question, only the model is replaced. Everything else runs for real.

## The testkit

`backend/testkit/` provides test doubles shared by every suite:

| Double | Replaces | Used by |
|---|---|---|
| `fake_workspace_mcp.py` | Google + workspace-mcp. A real MCP server (`MCPServer`) with the same tool names and signatures, seeded with a fictional company | integration, E2E, evals, demo |
| `seed/` | Your data: 6 emails, 5 events, 4 tasks, 5 documents with deliberate distractors | all |
| `fakes.FakeLlm` | Model provider. Replies with text or function calls computed from the request | unit, integration |
| `fakes.fake_embed` | Embedding model. Deterministic bag-of-words vectors | all |
| `scripted_brain.py` | Model provider. A rule-based "brain" that drives the real agents end to end | E2E, demo, eval baseline |

Because the fake MCP server speaks the real protocol over stdio, the tests exercise ADK's
`McpToolset`, the MCP client, process management and argument injection exactly as in
production.

## The pyramid

```
                 ┌──────────────────────┐
                 │  E2E (Playwright) 6  │  browser → React → FastAPI → ADK → MCP
               ┌─┴──────────────────────┴─┐
               │  Integration (pytest) 18 │  real MCP transport, runner, HTTP API, workflow
             ┌─┴──────────────────────────┴─┐
             │  Unit: backend 75 · UI 22    │  pure logic, components with mocked fetch
             └──────────────────────────────┘
```

### Backend unit (`backend/tests/unit`)

Chunking invariants, the vector store (ranking, incremental re-indexing, deletions), the
path-traversal boundary, file tools, the model factory, settings validation (including that
secrets never appear in `repr`), error mapping, title extraction, scheduler registration,
embedding batching and retry on rate limits, PDF/DOCX extraction, and the eval metrics.

### Backend integration (`backend/tests/integration`)

- **MCP.** Tool discovery, automatic `user_google_email` injection, sending email (checked
  in the fake server's outbox), the report toolset being read-only.
- **Multi-agent delegation.** Coordinator → `AgentTool(files_agent)` → `search_knowledge`, and
  coordinator → `AgentTool(workspace_agent)` → `search_gmail_messages` over MCP. The scripted
  model emits real function calls, so ADK performs real delegation.
- **Report workflow.** Three scouts run in parallel over MCP, join, write, export and email.
  The test asserts that each source reached the writer, that promotions were filtered out
  and that the email was delivered.
- **HTTP API.** SSE chat stream, session persistence and deletion, folder lifecycle, report
  generation, serving the built UI with an SPA fallback and no path traversal.

### Frontend (`frontend/src/**/*.test.*`, Vitest + Testing Library)

The chat reducer (a pure state machine), the SSE parser (including events split across
network chunks), and page tests that render the real router with a `fetch` mock that serves
JSON and streamed SSE.

### End-to-end (`frontend/e2e`, Playwright)

Playwright starts the real backend with `testkit.demo_server` and the Vite dev server, then
plays one user journey: check the settings, index a folder (including a validation error),
chat through the files agent and reload to restore history, chat through the Workspace agent,
generate and receive a report, delete a conversation.

## Bugs these tests caught during development

- **MCP 2.x renamed fields** (`inputSchema` → `input_schema`, `isError` → `is_error`). Unit
  tests with mocks would have passed. The integration test against a real MCP server failed.
- **A report was marked ready before delivery finished.** A client polling the status (and
  the shutdown hook) could close the MCP connection while the email was being sent. The fix
  was to mark it ready only after delivery and to wait for in-flight reports on shutdown.
- **Recent Chrome returns a Promise from `scrollIntoView()`.** An effect written as
  `() => el.scrollIntoView()` returned it to React as a "cleanup" and crashed the page.
  jsdom never showed it; the Playwright run did.
- **Starting a conversation remounted the chat page.** Navigating from `/` to `/chat/:id`
  switched route objects and dropped in-memory state mid-stream. It is now one route with an
  optional segment.

## Running

```bash
make test-backend     # pytest (unit + integration), ~15 s
make test-frontend    # vitest, ~4 s
make e2e              # playwright, ~30 s (first run: npx playwright install chromium)
make coverage         # backend ~91%, frontend ~88% lines
cd backend && .venv/bin/pytest -m integration   # only integration tests
```

CI runs all of it on every push (`.github/workflows/ci.yml`): the backend on Python 3.11, 3.12
and 3.13, then the frontend, the E2E suite, and an offline eval smoke run whose leaderboard
is posted to the job summary.
