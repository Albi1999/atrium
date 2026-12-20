import clsx from "clsx";
import { ArrowUp, Check, Loader2, MessageSquarePlus, Sparkles, Trash2 } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { Button, ErrorBanner, Markdown } from "../components/ui";
import { api } from "../lib/api";
import { useChat, type UiMessage } from "../lib/chat";
import { formatRelative, toolLabel, useResource } from "../lib/hooks";

const SUGGESTIONS = [
  "What do I have on my calendar today?",
  "Summarize the unread emails that need a reply",
  "What do my notes say about the ACME rollout?",
  "Prepare me for my next meeting",
];

export function ChatPage() {
  const { sessionId } = useParams();
  const navigate = useNavigate();
  const sessions = useResource(api.sessions);

  const onSessionCreated = useCallback(
    (id: string) => {
      navigate(`/chat/${id}`, { replace: true });
    },
    [navigate],
  );
  const { state, send, load } = useChat(onSessionCreated);

  useEffect(() => {
    if (sessionId === state.sessionId) return;
    if (!sessionId) {
      load(null, []);
      return;
    }
    api
      .session(sessionId)
      .then((history) => load(history.id, history.messages))
      .catch(() => navigate("/chat", { replace: true }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId]);

  useEffect(() => {
    if (!state.busy) void sessions.refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state.busy]);

  const remove = async (id: string) => {
    await api.deleteSession(id);
    if (id === sessionId) navigate("/chat");
    void sessions.refresh();
  };

  return (
    <div className="flex h-full min-h-0">
      <section aria-label="Conversations" className="flex w-64 shrink-0 flex-col border-r border-line">
        <div className="p-3">
          <Button className="w-full justify-center" onClick={() => navigate("/chat")}>
            <MessageSquarePlus className="size-4" aria-hidden /> New chat
          </Button>
        </div>
        <ul className="flex-1 space-y-0.5 overflow-y-auto px-2 pb-3">
          {sessions.data?.map((s) => (
            <li key={s.id} className="group relative">
              <button
                onClick={() => navigate(`/chat/${s.id}`)}
                className={clsx(
                  "w-full rounded-lg px-3 py-2 pr-8 text-left transition",
                  s.id === sessionId ? "bg-elevated text-white" : "text-slate-300 hover:bg-elevated/60",
                )}
              >
                <span className="block truncate text-sm">{s.title}</span>
                <span className="text-xs text-muted">{formatRelative(new Date(s.updated_at * 1000))}</span>
              </button>
              <button
                aria-label={`Delete conversation ${s.title}`}
                onClick={() => void remove(s.id)}
                className="absolute top-2.5 right-2 hidden rounded p-1 text-muted hover:text-red-300 group-hover:block"
              >
                <Trash2 className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="flex min-w-0 flex-1 flex-col">
        <Conversation messages={state.messages} onSuggestion={send} />
        <Composer busy={state.busy} onSend={send} />
      </section>
    </div>
  );
}

function Conversation({ messages, onSuggestion }: { messages: UiMessage[]; onSuggestion: (t: string) => void }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Braces matter: modern browsers return a Promise from scrollIntoView, and an effect
    // must not return anything but a cleanup function.
    end.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  if (!messages.length) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-6 px-6">
        <div className="text-center">
          <Sparkles className="mx-auto size-8 text-indigo-300" aria-hidden />
          <h1 className="mt-3 text-2xl font-semibold text-white">How can I help today?</h1>
          <p className="mt-1 text-sm text-muted">Ask about your email, calendar, tasks or your own files.</p>
        </div>
        <div className="grid w-full max-w-2xl grid-cols-1 gap-2 sm:grid-cols-2">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              onClick={() => onSuggestion(s)}
              className="rounded-xl border border-line bg-panel px-4 py-3 text-left text-sm text-slate-300 transition hover:border-indigo-500/50 hover:text-white"
            >
              {s}
            </button>
          ))}
        </div>
      </div>
    );
  }

  return (
    <div className="flex-1 overflow-y-auto" aria-live="polite">
      <div className="mx-auto flex max-w-3xl flex-col gap-6 px-6 py-8">
        {messages.map((m) => (
          <Message key={m.id} message={m} />
        ))}
        <div ref={end} />
      </div>
    </div>
  );
}

function Message({ message }: { message: UiMessage }) {
  if (message.role === "user") {
    return (
      <div className="self-end rounded-2xl rounded-br-md bg-accent/90 px-4 py-2.5 text-sm whitespace-pre-wrap text-white" data-testid="user-message">
        {message.content}
      </div>
    );
  }
  return (
    <article className="flex flex-col gap-2" data-testid="assistant-message">
      {!!message.activity?.length && (
        <ul className="flex flex-wrap gap-2" aria-label="Agent activity">
          {message.activity.map((a, i) => (
            <li key={i} className="flex items-center gap-1.5 rounded-full bg-elevated px-2.5 py-1 text-xs text-slate-300">
              {a.done ? <Check className="size-3 text-emerald-400" aria-hidden /> : <Loader2 className="size-3 animate-spin" aria-hidden />}
              {toolLabel(a.name)}
            </li>
          ))}
        </ul>
      )}
      {message.content ? (
        <div className={clsx(message.streaming && "cursor-blink")}>
          <Markdown>{message.content}</Markdown>
        </div>
      ) : (
        message.streaming && <p className="cursor-blink text-sm text-muted">Thinking</p>
      )}
      {message.error && <ErrorBanner message={message.error} />}
    </article>
  );
}

function Composer({ busy, onSend }: { busy: boolean; onSend: (text: string) => void }) {
  const [text, setText] = useState("");
  const submit = (event?: FormEvent) => {
    event?.preventDefault();
    const value = text.trim();
    if (!value || busy) return;
    onSend(value);
    setText("");
  };
  const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) submit(event);
  };
  return (
    <form onSubmit={submit} className="border-t border-line p-4">
      <div className="mx-auto flex max-w-3xl items-end gap-2 rounded-2xl border border-line bg-panel p-2 focus-within:border-indigo-500/60">
        <textarea
          aria-label="Message"
          rows={1}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          placeholder="Ask Atrium anything…"
          className="max-h-48 min-h-10 flex-1 resize-none bg-transparent px-3 py-2 text-sm text-white outline-none placeholder:text-muted"
        />
        <Button type="submit" aria-label="Send" disabled={busy || !text.trim()} className="size-10 justify-center rounded-xl p-0">
          {busy ? <Loader2 className="size-4 animate-spin" /> : <ArrowUp className="size-4" />}
        </Button>
      </div>
    </form>
  );
}
