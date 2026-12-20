import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { json, mockApi, sse } from "../test/fetch";
import { renderAt } from "../test/render";

beforeEach(() => vi.unstubAllGlobals());

describe("ChatPage", () => {
  it("streams an answer, shows agent activity and opens the new session", async () => {
    let sessions: unknown[] = [];
    const calls = mockApi({
      "GET /sessions": () => json(sessions),
      "POST /chat": () => {
        sessions = [{ id: "s1", title: "What is on today?", updated_at: Date.now() / 1000 }];
        return sse([
          { event: "session", data: { session_id: "s1" } },
          { event: "tool_call", data: { name: "workspace_agent", args: {} } },
          { event: "tool_result", data: { name: "workspace_agent" } },
          { event: "token", data: { text: "You have **3 meetings**" } },
          { event: "token", data: { text: " today." } },
          { event: "done", data: { session_id: "s1" } },
        ]);
      },
    });
    const { router } = renderAt("/chat");
    const user = userEvent.setup();

    await user.type(screen.getByLabelText("Message"), "What is on today?{Enter}");

    const answer = await screen.findByTestId("assistant-message");
    await waitFor(() => expect(answer).toHaveTextContent("You have 3 meetings today."));
    expect(within(answer).getByText("3 meetings").tagName).toBe("STRONG");
    expect(within(answer).getByText("Google Workspace agent")).toBeInTheDocument();
    expect(router.state.location.pathname).toBe("/chat/s1");
    expect(calls.find((c) => c.key === "POST /chat")?.body).toEqual({
      message: "What is on today?",
      session_id: null,
    });
    expect(await screen.findByRole("button", { name: /^What is on today\?/ })).toBeInTheDocument();
  });

  it("sends a suggestion with one click", async () => {
    mockApi({
      "GET /sessions": () => json([]),
      "POST /chat": () => sse([{ event: "done", data: { session_id: "s2" } }]),
    });
    renderAt("/chat");
    await userEvent.click(screen.getByRole("button", { name: "What do I have on my calendar today?" }));
    expect(await screen.findByTestId("user-message")).toHaveTextContent("calendar today");
  });

  it("shows provider errors inside the conversation", async () => {
    mockApi({
      "GET /sessions": () => json([]),
      "POST /chat": () =>
        sse([
          { event: "session", data: { session_id: "s3" } },
          { event: "error", data: { message: "The model provider rate limit was reached." } },
          { event: "done", data: { session_id: "s3" } },
        ]),
    });
    renderAt("/chat");
    await userEvent.type(screen.getByLabelText("Message"), "Hi{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("rate limit");
  });

  it("restores a stored conversation from the URL", async () => {
    mockApi({
      "GET /sessions": () => json([{ id: "s1", title: "Budget", updated_at: 0 }]),
      "GET /sessions/s1": () =>
        json({
          id: "s1",
          title: "Budget",
          messages: [
            { role: "user", content: "How much over budget are we?" },
            { role: "assistant", content: "12% over plan.", tools: ["files_agent"] },
          ],
        }),
    });
    renderAt("/chat/s1");
    expect(await screen.findByText("12% over plan.")).toBeInTheDocument();
    expect(screen.getByText("Local files agent")).toBeInTheDocument();
  });
});

describe("KnowledgePage", () => {
  it("adds a folder and shows validation errors from the API", async () => {
    let folders: unknown[] = [];
    const calls = mockApi({
      "GET /folders": () => json(folders),
      "POST /folders": (init) => {
        const { path } = JSON.parse(String(init?.body));
        if (path === "/nope") return json({ detail: "Not a directory: /nope" }, 400);
        folders = [{ id: 1, path, status: "ready", error: null, file_count: 4, chunk_count: 9, indexed_at: null }];
        return json(folders[0], 201);
      },
    });
    renderAt("/knowledge");
    const user = userEvent.setup();
    const input = await screen.findByLabelText("Folder path");

    await user.type(input, "/nope");
    await user.click(screen.getByRole("button", { name: /add folder/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Not a directory");

    await user.clear(input);
    await user.type(input, "/Users/me/notes");
    await user.click(screen.getByRole("button", { name: /add folder/i }));
    const list = await screen.findByRole("list", { name: "Indexed folders" });
    expect(list).toHaveTextContent("/Users/me/notes");
    expect(list).toHaveTextContent("4 files · 9 passages");
    expect(calls.filter((c) => c.key === "POST /folders")).toHaveLength(2);
  });
});

describe("ReportsPage", () => {
  it("lists reports and renders the latest one", async () => {
    const report = {
      id: 7,
      created_at: "2026-03-16 07:30:00",
      trigger: "scheduled",
      status: "ready",
      title: "Big ACME day",
      content: "# Big ACME day\n\n## Top priorities\n1. Sign off the rollout",
      error: null,
      emailed: 1,
      export_path: "/tmp/r.md",
    };
    mockApi({
      "GET /reports": () => json({ reports: [report], running: false, next_run: "2026-03-17T07:30:00+01:00" }),
      "GET /reports/7": () => json(report),
    });
    renderAt("/reports");
    expect(await screen.findByRole("heading", { name: "Top priorities" })).toBeInTheDocument();
    expect(screen.getByText("emailed")).toBeInTheDocument();
    expect(screen.getByText(/Next scheduled briefing/)).toBeInTheDocument();
  });

  it("explains a conflict when a report is already running", async () => {
    mockApi({
      "GET /reports": () => json({ reports: [], running: false, next_run: null }),
      "POST /reports": () => json({ detail: "A report is already being generated" }, 409),
    });
    renderAt("/reports");
    await userEvent.click(await screen.findByRole("button", { name: /generate now/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already being generated");
  });
});

describe("SettingsPage", () => {
  it("tells the user which key is missing", async () => {
    mockApi({
      "GET /status": () =>
        json({
          version: "0.1.0",
          chat_model: { model: "gemini/gemini-flash-latest", provider: "gemini", local: false, api_key_env: "GEMINI_API_KEY", configured: false },
          embedding_model: { model: "ollama/nomic-embed-text", provider: "ollama", local: true, api_key_env: null, configured: true },
          workspace: { mode: "disabled", connected: false, tools: 0 },
          knowledge: { folders: 0, files: 0, chunks: 0 },
          report: { enabled: true, time: "07:30", timezone: "Europe/Rome", email: false, export_dir: "/data/reports", next_run: null },
        }),
    });
    renderAt("/settings");
    expect(await screen.findByText(/set GEMINI_API_KEY in \.env/)).toBeInTheDocument();
    expect(screen.getByText("local")).toBeInTheDocument();
    expect(screen.getByText(/Set WORKSPACE_MCP_MODE=stdio/)).toBeInTheDocument();
  });

  it("starts Google sign-in when Workspace is connected", async () => {
    const calls = mockApi({
      "GET /status": () =>
        json({
          version: "0.1.0",
          chat_model: { model: "gemini/gemini-flash-latest", provider: "gemini", local: false, api_key_env: "GEMINI_API_KEY", configured: true },
          embedding_model: { model: "gemini/gemini-embedding-001", provider: "gemini", local: false, api_key_env: "GEMINI_API_KEY", configured: true },
          workspace: { mode: "stdio", connected: true, tools: 22 },
          knowledge: { folders: 0, files: 0, chunks: 0 },
          report: { enabled: true, time: "07:30", timezone: "Europe/Rome", email: true, export_dir: "/data/reports", next_run: null },
        }),
      "POST /workspace/connect": () => json({ url: "https://accounts.google.com/o/oauth2/auth?state=x", message: "ok" }),
    });
    renderAt("/settings");
    await userEvent.click(await screen.findByRole("button", { name: /Connect Google account/ }));
    expect(await screen.findByRole("link", { name: /Open sign-in page/ })).toHaveAttribute(
      "href",
      "https://accounts.google.com/o/oauth2/auth?state=x",
    );
    expect(calls.map((c) => c.key)).toContain("POST /workspace/connect");
  });
});
