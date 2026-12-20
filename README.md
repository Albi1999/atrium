# Atrium

[![CI](https://github.com/Albi1999/atrium/actions/workflows/ci.yml/badge.svg)](https://github.com/Albi1999/atrium/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python](https://img.shields.io/badge/python-3.11%20|%203.12%20|%203.13-blue)
![React](https://img.shields.io/badge/react-19-61dafb)

**A local-first multi-agent assistant for your Google Workspace and your own files.**
Chat with your email, calendar, tasks and documents, and get a briefing every morning. It runs on
your machine, works with free model tiers or fully local models, and is built on
[Google's Agent Development Kit (ADK)](https://github.com/google/adk-python) and the
[Model Context Protocol](https://modelcontextprotocol.io).

![Atrium chat](docs/images/chat.png)

<table>
  <tr>
    <td><img src="docs/images/reports.png" alt="Daily report"></td>
    <td><img src="docs/images/knowledge.png" alt="Knowledge folders"></td>
    <td><img src="docs/images/settings.png" alt="Settings"></td>
  </tr>
</table>

<sub>Screenshots from the offline demo (`make demo`), which replaces the model with a scripted stand-in.</sub>

## What it does

- **Chat across sources.** A coordinator agent delegates to a Google Workspace specialist
  (Gmail, Calendar, Drive, Docs, Tasks via MCP) and a local-files specialist (RAG over folders you
  choose). It can combine both in one answer, e.g. *"prepare me for today's ACME review"*.
- **Daily briefing.** Every morning a graph workflow gathers your calendar, inbox and tasks in
  parallel and writes a prioritised briefing. You can read it in the app, get it in your Gmail
  and keep it as a Markdown file.
- **Any model provider.** Gemini through the free [AI Studio](https://aistudio.google.com/apikey)
  tier by default. Ollama for fully local use, or OpenAI, Anthropic, Groq and anything else
  [LiteLLM](https://docs.litellm.ai/docs/providers) supports. You switch with one line in `.env`.
- **Private by design.** It binds to `127.0.0.1` only, file access is confined to the folders you
  add, the agents can only read files, and scheduled jobs only get read-only Workspace tools.

## Highlights for reviewers

| Area | What to look at |
|---|---|
| Multi-agent design | Coordinator + specialists as `AgentTool`s; report pipeline as an ADK 2 graph `Workflow` with fan-out and `JoinNode` ([architecture](docs/architecture.md)) |
| Tool integration | Real MCP over stdio/HTTP with ADK `McpToolset`, plus a direct MCP client for deterministic actions |
| RAG | Incremental indexing, exact cosine search in NumPy over SQLite: no vector DB to install |
| Testing | 100 backend + 23 frontend tests, 6 Playwright E2E journeys, all offline ([strategy](docs/testing.md)) |
| Evaluation | Provider comparison harness: trajectory, fact recall, grounding, safety, latency, tokens, cost ([evals](docs/evaluation.md)) |
| Engineering | Typed FastAPI + SSE streaming, React 19 + TypeScript, CI on Python 3.11–3.13, Docker |

## Quick start

Requirements: Python 3.11+, Node 20+.

```bash
git clone https://github.com/Albi1999/atrium.git && cd atrium
make install        # backend venv + frontend packages
make env            # creates .env from .env.example
```

Put a free Gemini key in `.env` (`GEMINI_API_KEY=...`), then:

```bash
make start          # builds the UI and serves everything on http://127.0.0.1:8765
```

Try it **without any key or Google account**. The offline demo uses fake Google data and a scripted model:

```bash
make demo
```

For development with hot reload, run `make dev` (API on `:8765`, UI on `:5173`).

### Connect Google Workspace

Atrium talks to Google through the open-source
[workspace-mcp](https://github.com/taylorwilsdon/google_workspace_mcp) server. Create a Desktop
OAuth client in Google Cloud and set `WORKSPACE_MCP_MODE=stdio` in `.env`. Atrium then starts
the server itself. The step-by-step guide is in [docs/google-workspace.md](docs/google-workspace.md).

### Use a local model

```bash
ollama pull qwen3:8b && ollama pull nomic-embed-text
```

```dotenv
CHAT_MODEL=ollama_chat/qwen3:8b
EMBEDDING_MODEL=ollama/nomic-embed-text
```

## Architecture at a glance

```mermaid
flowchart LR
    UI[React UI] -- REST + SSE --> API[FastAPI]
    API --> Chat[ChatService<br/>ADK Runner]
    API --> Reports[ReportService<br/>APScheduler]
    Chat --> Coord[atrium<br/>coordinator]
    Coord -- AgentTool --> WA[workspace_agent]
    Coord -- AgentTool --> FA[files_agent]
    WA -- McpToolset --> MCP[(workspace-mcp<br/>Gmail · Calendar · Drive · Tasks)]
    FA --> KB[(Knowledge base<br/>SQLite + NumPy)]
    Reports --> WF[daily_report Workflow]
    WF -- read-only tools --> MCP
    Reports -- email --> MCP
```

The design decisions and their trade-offs are covered in [docs/architecture.md](docs/architecture.md).

## Testing and evaluation

```bash
make test           # backend (unit + integration), frontend, E2E
make coverage       # ~91% backend, ~88% frontend lines
make eval MODELS="gemini/gemini-flash-latest ollama_chat/qwen3:8b" EVAL_ARGS="--repeats 3 --delay 4"
```

Every suite runs offline. A fake Google Workspace MCP server, seeded with a fictional
company, is used by the integration tests, the E2E journey, the demo and the evals alike, so
they all exercise the real MCP transport and the real agents.

## Project layout

```
backend/
  src/atrium/      agents, tools, RAG, services, API
  testkit/         fake MCP server, seed data, fake & scripted models, demo server
  tests/           unit/ and integration/
  evals/           provider comparison harness and cases
frontend/
  src/             React app (pages, components, typed API client)
  e2e/             Playwright journeys
docs/              architecture, Google setup, testing, evaluation
```

## Configuration

Every option is documented in [`.env.example`](.env.example). The most common ones:

| Variable | Default | Purpose |
|---|---|---|
| `CHAT_MODEL` | `gemini/gemini-flash-latest` | Model for all agents (any LiteLLM string) |
| `EMBEDDING_MODEL` | `gemini/gemini-embedding-001` | Model for RAG embeddings |
| `WORKSPACE_MCP_MODE` | `disabled` | `stdio`, `http` or `disabled` |
| `REPORT_TIME` / `TIMEZONE` | `07:30` / `UTC` | When the daily briefing runs |
| `REPORT_EMAIL_ENABLED` | `false` | Also send the briefing to `USER_GOOGLE_EMAIL` |

## License

[MIT](LICENSE)
