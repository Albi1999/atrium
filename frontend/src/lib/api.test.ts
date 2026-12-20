import { describe, expect, it } from "vitest";

import { sse } from "../test/fetch";
import { parseSse, type ChatEvent } from "./api";
import { formatRelative, parseUtc, toolLabel } from "./hooks";

async function collect(stream: ReadableStream<Uint8Array>) {
  const events: ChatEvent[] = [];
  for await (const event of parseSse(stream)) events.push(event);
  return events;
}

describe("parseSse", () => {
  it("parses typed events with CRLF separators", async () => {
    const response = sse([
      { event: "session", data: { session_id: "s1" } },
      { event: "token", data: { text: "Hi" } },
      { event: "done", data: { session_id: "s1" } },
    ]);
    expect(await collect(response.body!)).toEqual([
      { type: "session", session_id: "s1" },
      { type: "token", text: "Hi" },
      { type: "done", session_id: "s1" },
    ]);
  });

  it("handles events split across network chunks", async () => {
    const raw = 'event: token\ndata: {"text": "Hello wor';
    const rest = 'ld"}\n\nevent: done\ndata: {"session_id": "x"}\n\n';
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(encoder.encode(raw));
        c.enqueue(encoder.encode(rest));
        c.close();
      },
    });
    expect(await collect(stream)).toEqual([
      { type: "token", text: "Hello world" },
      { type: "done", session_id: "x" },
    ]);
  });
});

describe("formatting helpers", () => {
  const now = new Date("2026-03-16T12:00:00Z");
  it.each([
    ["2026-03-16T11:59:30Z", "just now"],
    ["2026-03-16T11:45:00Z", "15 min ago"],
    ["2026-03-16T09:00:00Z", "3 h ago"],
    ["2026-03-14T12:00:00Z", "2 d ago"],
  ])("formatRelative(%s) = %s", (date, expected) => {
    expect(formatRelative(new Date(date), now)).toBe(expected);
  });

  it("treats SQLite timestamps as UTC", () => {
    expect(parseUtc("2026-03-16 08:30:00").toISOString()).toBe("2026-03-16T08:30:00.000Z");
    expect(parseUtc("2026-03-16T08:30:00+00:00").toISOString()).toBe("2026-03-16T08:30:00.000Z");
  });

  it("labels agents and tools for humans", () => {
    expect(toolLabel("workspace_agent")).toBe("Google Workspace agent");
    expect(toolLabel("search_knowledge")).toBe("search knowledge");
  });
});
