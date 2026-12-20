import { CheckCircle2, CircleAlert, CircleDashed, ExternalLink, LogIn } from "lucide-react";
import { useState, type ReactNode } from "react";

import { Badge, Button, ErrorBanner, PageHeader } from "../components/ui";
import { api, type ModelStatus } from "../lib/api";
import { useResource } from "../lib/hooks";

export function SettingsPage() {
  const { data: status, error } = useResource(api.status);

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader title="Settings" subtitle="Atrium is configured through the .env file. This page shows what is active." />
      <div className="flex-1 space-y-4 overflow-y-auto px-8 py-6">
        {error && <ErrorBanner message={`Cannot reach the backend: ${error}`} />}
        {status && (
          <>
            <Card title="Language models">
              <ModelRow label="Chat and agents" status={status.chat_model} />
              <ModelRow label="Embeddings" status={status.embedding_model} />
            </Card>

            <Card title="Google Workspace">
              <Row
                state={status.workspace.connected ? "ok" : status.workspace.mode === "disabled" ? "off" : "error"}
                label={`MCP server (${status.workspace.mode})`}
                detail={
                  status.workspace.connected
                    ? `${status.workspace.tools} tools available`
                    : status.workspace.error ?? "Set WORKSPACE_MCP_MODE=stdio and your OAuth client in .env"
                }
                extra={status.workspace.connected ? <ConnectGoogle /> : undefined}
              />
            </Card>

            <Card title="Local knowledge">
              <Row
                state={status.knowledge.folders ? "ok" : "off"}
                label={`${status.knowledge.folders} folders`}
                detail={`${status.knowledge.files} files, ${status.knowledge.chunks} indexed passages`}
              />
            </Card>

            <Card title="Daily report">
              <Row
                state={status.report.enabled ? "ok" : "off"}
                label={status.report.enabled ? `Every day at ${status.report.time} (${status.report.timezone})` : "Disabled"}
                detail={status.report.next_run ? `Next run ${new Date(status.report.next_run).toLocaleString()}` : undefined}
              />
              <Row
                state={status.report.email ? "ok" : "off"}
                label="Email delivery"
                detail={status.report.email ? "Sent to your Gmail address" : "REPORT_EMAIL_ENABLED=false"}
              />
              <Row state="ok" label="Markdown export" detail={status.report.export_dir} />
            </Card>

            <p className="text-xs text-muted">Atrium {status.version}</p>
          </>
        )}
      </div>
    </div>
  );
}

type SignIn = { state: "idle" | "starting" | "started" } | { state: "error"; message: string };

/** Starts Google sign-in from the backend's long-lived MCP connection. */
function ConnectGoogle() {
  const [signIn, setSignIn] = useState<SignIn>({ state: "idle" });
  const [url, setUrl] = useState<string | null>(null);
  const [message, setMessage] = useState("");

  async function start() {
    setSignIn({ state: "starting" });
    try {
      const result = await api.connectGoogle();
      setUrl(result.url);
      setMessage(result.message);
      setSignIn({ state: "started" });
    } catch (err) {
      setSignIn({ state: "error", message: err instanceof Error ? err.message : String(err) });
    }
  }

  return (
    <div className="flex flex-col items-end gap-1 text-right">
      <Button variant="ghost" onClick={start} disabled={signIn.state === "starting"}>
        <LogIn className="size-4" /> {signIn.state === "starting" ? "Starting…" : "Connect Google account"}
      </Button>
      {signIn.state === "started" && !url && <p className="max-w-xs text-xs text-emerald-300">{message}</p>}
      {signIn.state === "started" && url && (
        <p className="max-w-xs text-xs text-muted">
          Finish signing in in your browser, then ask your question again.{" "}
          <a href={url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline">
            Open sign-in page <ExternalLink className="size-3" />
          </a>
        </p>
      )}
      {signIn.state === "error" && <p className="max-w-xs text-xs text-red-300">{signIn.message}</p>}
    </div>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-xl border border-line bg-panel">
      <h2 className="border-b border-line px-4 py-3 text-sm font-medium text-white">{title}</h2>
      <div className="divide-y divide-line">{children}</div>
    </section>
  );
}

const ICONS = {
  ok: <CheckCircle2 className="size-4 text-emerald-400" aria-label="ok" />,
  error: <CircleAlert className="size-4 text-red-400" aria-label="error" />,
  off: <CircleDashed className="size-4 text-muted" aria-label="off" />,
};

function Row({ state, label, detail, extra }: { state: keyof typeof ICONS; label: string; detail?: string; extra?: ReactNode }) {
  return (
    <div className="flex items-center gap-3 px-4 py-3">
      {ICONS[state]}
      <div className="min-w-0 flex-1">
        <p className="text-sm text-white">{label}</p>
        {detail && <p className="truncate text-xs text-muted">{detail}</p>}
      </div>
      {extra}
    </div>
  );
}

function ModelRow({ label, status }: { label: string; status: ModelStatus }) {
  return (
    <Row
      state={status.configured ? "ok" : "error"}
      label={label}
      detail={status.configured ? status.model : `${status.model} — set ${status.api_key_env} in .env`}
      extra={<Badge tone={status.local ? "green" : "slate"}>{status.local ? "local" : status.provider}</Badge>}
    />
  );
}
