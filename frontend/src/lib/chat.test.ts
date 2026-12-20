import { describe, expect, it } from "vitest";

import { chatReducer, initialChatState, type ChatState } from "./chat";

const run = (...actions: Parameters<typeof chatReducer>[1][]): ChatState =>
  actions.reduce(chatReducer, initialChatState);

describe("chatReducer", () => {
  it("adds the user message and a streaming assistant placeholder", () => {
    const state = run({ type: "send", text: "Hi" });
    expect(state.busy).toBe(true);
    expect(state.messages.map((m) => [m.role, m.content, m.streaming])).toEqual([
      ["user", "Hi", undefined],
      ["assistant", "", true],
    ]);
  });

  it("appends streamed tokens and records the session", () => {
    const state = run(
      { type: "send", text: "Hi" },
      { type: "event", event: { type: "session", session_id: "s1" } },
      { type: "event", event: { type: "token", text: "Hel" } },
      { type: "event", event: { type: "token", text: "lo" } },
    );
    expect(state.sessionId).toBe("s1");
    expect(state.messages.at(-1)?.content).toBe("Hello");
  });

  it("tracks agent activity from tool calls to results", () => {
    let state = run(
      { type: "send", text: "Emails?" },
      { type: "event", event: { type: "tool_call", name: "workspace_agent", args: {} } },
      { type: "event", event: { type: "tool_call", name: "files_agent", args: {} } },
    );
    expect(state.messages.at(-1)?.activity).toEqual([
      { name: "workspace_agent", done: false },
      { name: "files_agent", done: false },
    ]);
    state = chatReducer(state, { type: "event", event: { type: "tool_result", name: "files_agent" } });
    expect(state.messages.at(-1)?.activity?.map((a) => a.done)).toEqual([false, true]);
  });

  it("finishes the turn on done and marks every activity complete", () => {
    const state = run(
      { type: "send", text: "Hi" },
      { type: "event", event: { type: "tool_call", name: "files_agent", args: {} } },
      { type: "event", event: { type: "done", session_id: "s1" } },
    );
    const last = state.messages.at(-1)!;
    expect(state.busy).toBe(false);
    expect(last.streaming).toBe(false);
    expect(last.activity).toEqual([{ name: "files_agent", done: true }]);
  });

  it("shows backend errors and network failures on the assistant message", () => {
    const backend = run(
      { type: "send", text: "Hi" },
      { type: "event", event: { type: "error", message: "rate limit" } },
    );
    expect(backend.messages.at(-1)?.error).toBe("rate limit");

    const network = run({ type: "send", text: "Hi" }, { type: "fail", message: "offline" });
    expect(network.busy).toBe(false);
    expect(network.messages.at(-1)).toMatchObject({ error: "offline", streaming: false });
  });

  it("loads a stored conversation with its tool history", () => {
    const state = run({
      type: "load",
      sessionId: "s9",
      messages: [
        { role: "user", content: "Q" },
        { role: "assistant", content: "A", tools: ["files_agent"] },
      ],
    });
    expect(state.sessionId).toBe("s9");
    expect(state.messages[1].activity).toEqual([{ name: "files_agent", done: true }]);
  });
});
