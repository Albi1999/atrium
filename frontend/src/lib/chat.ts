import { useCallback, useReducer, useRef } from "react";

import { api, type ChatEvent, type ChatMessage } from "./api";

export interface ToolActivity {
  name: string;
  done: boolean;
}

export interface UiMessage extends ChatMessage {
  id: string;
  streaming?: boolean;
  error?: string;
  activity?: ToolActivity[];
}

export interface ChatState {
  sessionId: string | null;
  messages: UiMessage[];
  busy: boolean;
}

export type ChatAction =
  | { type: "load"; sessionId: string | null; messages: ChatMessage[] }
  | { type: "send"; text: string }
  | { type: "event"; event: ChatEvent }
  | { type: "fail"; message: string };

let counter = 0;
const nextId = () => `m${++counter}`;

export const initialChatState: ChatState = { sessionId: null, messages: [], busy: false };

function updateLast(messages: UiMessage[], update: (m: UiMessage) => UiMessage): UiMessage[] {
  if (!messages.length) return messages;
  return [...messages.slice(0, -1), update(messages[messages.length - 1])];
}

/** Pure state machine for a streamed conversation (unit-tested in chat.test.ts). */
export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "load":
      return {
        sessionId: action.sessionId,
        busy: false,
        messages: action.messages.map((m) => ({
          ...m,
          id: nextId(),
          activity: m.tools?.map((name) => ({ name, done: true })),
        })),
      };
    case "send":
      return {
        ...state,
        busy: true,
        messages: [
          ...state.messages,
          { id: nextId(), role: "user", content: action.text },
          { id: nextId(), role: "assistant", content: "", streaming: true, activity: [] },
        ],
      };
    case "fail":
      return {
        ...state,
        busy: false,
        messages: updateLast(state.messages, (m) => ({ ...m, streaming: false, error: action.message })),
      };
    case "event": {
      const { event } = action;
      switch (event.type) {
        case "session":
          return { ...state, sessionId: event.session_id };
        case "token":
          return {
            ...state,
            messages: updateLast(state.messages, (m) => ({ ...m, content: m.content + event.text })),
          };
        case "tool_call":
          return {
            ...state,
            messages: updateLast(state.messages, (m) => ({
              ...m,
              activity: [...(m.activity ?? []), { name: event.name, done: false }],
            })),
          };
        case "tool_result":
          return {
            ...state,
            messages: updateLast(state.messages, (m) => {
              const activity = [...(m.activity ?? [])];
              const index = activity.findIndex((a) => a.name === event.name && !a.done);
              if (index !== -1) activity[index] = { ...activity[index], done: true };
              return { ...m, activity };
            }),
          };
        case "error":
          return {
            ...state,
            messages: updateLast(state.messages, (m) => ({ ...m, error: event.message })),
          };
        case "done":
          return {
            ...state,
            busy: false,
            sessionId: event.session_id,
            messages: updateLast(state.messages, (m) => ({
              ...m,
              streaming: false,
              activity: m.activity?.map((a) => ({ ...a, done: true })),
            })),
          };
      }
    }
  }
}

export function useChat(onSessionCreated?: (id: string) => void) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const abort = useRef<AbortController | null>(null);

  const send = useCallback(
    async (text: string) => {
      abort.current?.abort();
      const controller = new AbortController();
      abort.current = controller;
      dispatch({ type: "send", text });
      try {
        for await (const event of api.chat(text, state.sessionId, controller.signal)) {
          dispatch({ type: "event", event });
          if (event.type === "session" && !state.sessionId) onSessionCreated?.(event.session_id);
        }
      } catch (err) {
        if (!controller.signal.aborted) {
          dispatch({ type: "fail", message: err instanceof Error ? err.message : String(err) });
        }
      }
    },
    [state.sessionId, onSessionCreated],
  );

  const load = useCallback((sessionId: string | null, messages: ChatMessage[]) => {
    abort.current?.abort();
    dispatch({ type: "load", sessionId, messages });
  }, []);

  return { state, send, load };
}
