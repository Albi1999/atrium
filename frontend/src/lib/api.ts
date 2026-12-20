// Typed client for the Atrium backend.

export interface SessionSummary {
  id: string;
  title: string;
  updated_at: number;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
  tools?: string[];
  timestamp?: number;
}

export interface SessionHistory {
  id: string;
  title: string;
  messages: ChatMessage[];
}

export interface Report {
  id: number;
  created_at: string;
  trigger: "scheduled" | "manual";
  status: "running" | "ready" | "error";
  title: string | null;
  content?: string | null;
  error: string | null;
  emailed: number;
  export_path: string | null;
}

export interface ReportList {
  reports: Report[];
  running: boolean;
  next_run: string | null;
}

export interface Folder {
  id: number;
  path: string;
  status: "pending" | "indexing" | "ready" | "error";
  error: string | null;
  file_count: number;
  chunk_count: number;
  indexed_at: string | null;
}

export interface ModelStatus {
  model: string;
  provider: string;
  local: boolean;
  api_key_env: string | null;
  configured: boolean;
}

export interface Status {
  version: string;
  chat_model: ModelStatus;
  embedding_model: ModelStatus;
  workspace: { mode: string; connected: boolean; tools: number; error?: string };
  knowledge: { folders: number; files: number; chunks: number };
  report: {
    enabled: boolean;
    time: string;
    timezone: string;
    email: boolean;
    export_dir: string;
    next_run: string | null;
  };
}

export type ChatEvent =
  | { type: "session"; session_id: string }
  | { type: "token"; text: string }
  | { type: "tool_call"; name: string; args: Record<string, unknown> }
  | { type: "tool_result"; name: string }
  | { type: "error"; message: string }
  | { type: "done"; session_id: string };

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...init?.headers },
  });
  if (!response.ok) {
    let detail = response.statusText;
    try {
      detail = (await response.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(response.status, detail);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

/** Parse a Server-Sent Events byte stream into typed chat events. */
export async function* parseSse(stream: ReadableStream<Uint8Array>): AsyncGenerator<ChatEvent> {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, "\n");
    let boundary: number;
    while ((boundary = buffer.indexOf("\n\n")) !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let type = "message";
      const data: string[] = [];
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) type = line.slice(6).trim();
        else if (line.startsWith("data:")) data.push(line.slice(5).trimStart());
      }
      if (data.length) yield { type, ...JSON.parse(data.join("\n")) } as ChatEvent;
    }
  }
}

export const api = {
  status: () => request<Status>("/status"),
  connectGoogle: () =>
    request<{ url: string | null; message: string }>("/workspace/connect", { method: "POST" }),

  sessions: () => request<SessionSummary[]>("/sessions"),
  session: (id: string) => request<SessionHistory>(`/sessions/${id}`),
  deleteSession: (id: string) => request<void>(`/sessions/${id}`, { method: "DELETE" }),

  async *chat(message: string, sessionId: string | null, signal?: AbortSignal) {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message, session_id: sessionId }),
      signal,
    });
    if (!response.ok || !response.body) throw new ApiError(response.status, "Chat request failed");
    yield* parseSse(response.body);
  },

  reports: () => request<ReportList>("/reports"),
  report: (id: number) => request<Report>(`/reports/${id}`),
  generateReport: () => request<{ id: number }>("/reports", { method: "POST" }),
  deleteReport: (id: number) => request<void>(`/reports/${id}`, { method: "DELETE" }),

  folders: () => request<Folder[]>("/folders"),
  addFolder: (path: string) =>
    request<Folder>("/folders", { method: "POST", body: JSON.stringify({ path }) }),
  reindexFolder: (id: number) => request<void>(`/folders/${id}/reindex`, { method: "POST" }),
  removeFolder: (id: number) => request<void>(`/folders/${id}`, { method: "DELETE" }),
};
