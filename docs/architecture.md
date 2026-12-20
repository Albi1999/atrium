# Architecture

Atrium is a single local process: a FastAPI backend that hosts the ADK agents, the knowledge
base and the scheduler, and that serves the built React UI. Google data is reached through an
MCP server that runs as a child process (stdio) or alongside the app (streamable HTTP).

## Components

```mermaid
flowchart TB
    subgraph Browser
        UI[React app<br/>chat · reports · knowledge · settings]
    end

    subgraph Backend["Backend (FastAPI, one process)"]
        Routes[API routes<br/>/api/chat SSE · /api/reports · /api/folders · /api/status]
        Container[Container<br/>composition root]
        ChatSvc[ChatService<br/>ADK Runner + DatabaseSessionService]
        ReportSvc[ReportService<br/>ADK Runner + Workflow]
        Sched[APScheduler<br/>daily cron]
        KB[KnowledgeBase<br/>indexer + vector search]
        WSClient[WorkspaceClient<br/>direct MCP calls]
        DB[(SQLite<br/>folders · chunks · reports)]
        SessDB[(SQLite<br/>ADK sessions)]
    end

    subgraph External
        MCP[workspace-mcp<br/>stdio or HTTP]
        Google[(Google APIs)]
        LLM[(Model provider<br/>Gemini · Ollama · OpenAI · …)]
    end

    UI --> Routes --> Container
    Container --> ChatSvc & ReportSvc & KB & WSClient
    Sched --> ReportSvc
    ChatSvc --> SessDB
    KB --> DB
    ReportSvc --> DB
    ChatSvc & ReportSvc -. agents .-> LLM
    ChatSvc & ReportSvc -. McpToolset .-> MCP
    WSClient --> MCP --> Google
    KB -. embeddings .-> LLM
```

## Interactive chat: coordinator with specialists as tools

```mermaid
sequenceDiagram
    participant U as User
    participant C as atrium (coordinator)
    participant W as workspace_agent
    participant F as files_agent
    participant M as workspace-mcp
    participant K as KnowledgeBase

    U->>C: "Prepare me for today's ACME review"
    par
        C->>W: AgentTool(request="today's ACME meeting + related emails")
        W->>M: get_events / search_gmail_messages
        M-->>W: events, messages
        W-->>C: summary with times and senders
    and
        C->>F: AgentTool(request="constraints for ACME rollout")
        F->>K: search_knowledge
        K-->>F: passages + paths
        F-->>C: facts with file paths
    end
    C-->>U: one answer, every fact cited (streamed over SSE)
```

**Why `AgentTool` and not sub-agent transfer?** With transfer, control passes to a
specialist and the conversation continues there. With `AgentTool`, the coordinator stays in
charge, can call several specialists in one turn and merges their findings. That is the
behaviour cross-source questions need. Specialists get a self-contained request and cannot
see the conversation, which also keeps their context windows small.

**Instruction providers.** The coordinator's and the Workspace agent's instructions are
callables that inject the current date and time on every turn, so "today" is always right in a
long-running process.

## Daily report: a graph workflow

```mermaid
flowchart LR
    START((START)) --> Cal[calendar_scout]
    START --> Inbox[inbox_scout]
    START --> Tasks[tasks_scout]
    Cal --> Join{{gathered<br/>JoinNode}}
    Inbox --> Join
    Tasks --> Join
    Join --> Writer[report_writer]
    Writer --> State[(state.report)]
```

- Built with ADK 2's graph `Workflow`, which replaces the deprecated `SequentialAgent` and
  `ParallelAgent`. The scouts run concurrently.
- Each scout writes its digest to session state (`output_key`). The writer reads them through
  instruction templating (`{calendar_digest?}`), where `?` keeps a missing source from
  failing the run.
- **Least privilege.** Scouts get a `McpToolset` filtered to read-only tools, so a scheduled,
  unattended job can never send, modify or delete anything.
- Recently changed local files are computed in Python and passed in as state, because no
  model call is needed for that.
- Delivery is deterministic code, not an agent decision. The report is exported to Markdown,
  then emailed through `WorkspaceClient`, and only then marked `ready`. On shutdown, Atrium
  waits for reports still in flight.
- Without Workspace configured, the graph degrades to `START → report_writer`.

## Local knowledge (RAG)

```mermaid
flowchart LR
    Folder[User folder] --> Scan[scan<br/>skip .git, node_modules, binaries]
    Scan --> Diff{new or<br/>modified?}
    Diff -- no --> Skip[keep existing chunks]
    Diff -- yes --> Extract[extract text<br/>PDF · DOCX · text · code]
    Extract --> Chunk[paragraph-aware chunks<br/>with overlap]
    Chunk --> Embed[embed via LiteLLM<br/>batched, retried on 429]
    Embed --> Store[(SQLite BLOBs)]
    Query[query] --> QEmbed[embed] --> Search[matrix · vector<br/>top-k]
    Store --> Search
```

- **No vector database.** Personal folders produce thousands to tens of thousands of chunks.
  Exact cosine similarity over a NumPy matrix, loaded once and cached until the index
  changes, answers in milliseconds and removes a native dependency. In practice that
  dependency broke installs on some platforms during development.
- **Incremental indexing.** Files are compared by modification time; deleted files are
  forgotten. Re-indexing a large folder only embeds what changed.
- **One security boundary.** Every file tool resolves paths through
  `KnowledgeBase.resolve_inside_roots`, which rejects anything outside the folders the user
  added, including `..` traversal.

## Models

`atrium.llm.build_model` takes one LiteLLM-style string. `gemini/*` uses ADK's native Gemini
client, as ADK recommends, for the best feature support. Everything else goes through
`LiteLlm`. Embeddings always use LiteLLM. Changing provider means changing `CHAT_MODEL` and
nothing else.

## Streaming protocol

`POST /api/chat` returns Server-Sent Events:

| Event | Data | Meaning |
|---|---|---|
| `session` | `{session_id}` | Session created or reused |
| `tool_call` | `{name, args}` | The coordinator delegated to a specialist |
| `tool_result` | `{name}` | That specialist answered |
| `token` | `{text}` | Answer text (partial chunks when the provider streams) |
| `error` | `{message}` | A human-readable error (rate limits and bad keys are recognised) |
| `done` | `{session_id}` | Turn finished |

The UI consumes the stream with `fetch` and a small parser rather than `EventSource`, because
the request is a `POST` with a JSON body. A pure reducer turns events into UI state and also
tracks which agents are working.

## Persistence

| Data | Where |
|---|---|
| Conversations | ADK `DatabaseSessionService` (`data/sessions.sqlite3`) |
| Folders, chunks, embeddings, reports | `data/atrium.sqlite3` |
| Report exports | `data/reports/*.md` (or `REPORT_EXPORT_DIR`) |
| Google OAuth tokens | Managed by workspace-mcp in its own credentials directory |
