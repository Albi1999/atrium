import clsx from "clsx";
import { CalendarClock, FileText, Loader2, Mail, Newspaper, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { Badge, Button, EmptyState, ErrorBanner, Markdown, PageHeader } from "../components/ui";
import { api, ApiError, type Report } from "../lib/api";
import { formatRelative, parseUtc, useResource } from "../lib/hooks";

export function ReportsPage() {
  const { reportId } = useParams();
  const navigate = useNavigate();
  const list = useResource(api.reports, (data) => (data?.running ? 2000 : false));
  const [selected, setSelected] = useState<Report>();
  const [error, setError] = useState<string>();

  const reports = list.data?.reports ?? [];
  const activeId = reportId ? Number(reportId) : reports.find((r) => r.status === "ready")?.id;
  const activeStatus = reports.find((r) => r.id === activeId)?.status;

  useEffect(() => {
    if (activeId === undefined) return setSelected(undefined);
    api.report(activeId).then(setSelected, () => setSelected(undefined));
  }, [activeId, activeStatus]);

  const generate = async () => {
    setError(undefined);
    try {
      const { id } = await api.generateReport();
      await list.refresh();
      navigate(`/reports/${id}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start the report");
    }
  };

  const remove = async (id: number) => {
    await api.deleteReport(id);
    navigate("/reports");
    void list.refresh();
  };

  const nextRun = list.data?.next_run;
  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="Daily reports"
        subtitle={
          nextRun ? `Next scheduled briefing: ${new Date(nextRun).toLocaleString()}` : "Scheduled briefings are disabled"
        }
        actions={
          <Button onClick={generate} disabled={list.data?.running}>
            {list.data?.running ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />}
            {list.data?.running ? "Generating…" : "Generate now"}
          </Button>
        }
      />
      {(error || list.error) && (
        <div className="px-8 pt-4">
          <ErrorBanner message={error ?? list.error!} />
        </div>
      )}
      {list.data && !reports.length ? (
        <EmptyState icon={<Newspaper className="size-6" />} title="No reports yet">
          Atrium writes a briefing every morning from your calendar, inbox, tasks and recently changed files. Generate the
          first one now.
        </EmptyState>
      ) : (
        <div className="flex min-h-0 flex-1">
          <ul aria-label="Report history" className="w-72 shrink-0 space-y-1 overflow-y-auto border-r border-line p-3">
            {reports.map((r) => (
              <li key={r.id}>
                <button
                  onClick={() => navigate(`/reports/${r.id}`)}
                  className={clsx(
                    "w-full rounded-lg px-3 py-2.5 text-left transition",
                    r.id === activeId ? "bg-elevated" : "hover:bg-elevated/60",
                  )}
                >
                  <span className="block truncate text-sm text-white">
                    {r.title ?? (r.status === "running" ? "Generating…" : "Untitled report")}
                  </span>
                  <span className="mt-1 flex items-center gap-2 text-xs text-muted">
                    {formatRelative(parseUtc(r.created_at))}
                    <StatusBadge report={r} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <article className="min-w-0 flex-1 overflow-y-auto px-8 py-6">
            {selected && <ReportView report={selected} onDelete={() => void remove(selected.id)} />}
          </article>
        </div>
      )}
    </div>
  );
}

function StatusBadge({ report }: { report: Report }) {
  if (report.status === "running") return <Badge tone="indigo">running</Badge>;
  if (report.status === "error") return <Badge tone="red">failed</Badge>;
  return <Badge tone={report.trigger === "scheduled" ? "slate" : "green"}>{report.trigger}</Badge>;
}

function ReportView({ report, onDelete }: { report: Report; onDelete: () => void }) {
  if (report.status === "running") {
    return (
      <div className="flex items-center gap-3 text-sm text-muted">
        <Loader2 className="size-4 animate-spin" /> The agents are gathering your calendar, inbox and tasks…
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-3xl">
      <div className="mb-6 flex flex-wrap items-center gap-2 text-xs text-muted">
        <CalendarClock className="size-3.5" aria-hidden /> {parseUtc(report.created_at).toLocaleString()}
        {!!report.emailed && (
          <Badge tone="green">
            <Mail className="size-3" aria-hidden /> emailed
          </Badge>
        )}
        {report.export_path && (
          <span className="inline-flex items-center gap-1" title={report.export_path}>
            <FileText className="size-3.5" aria-hidden /> saved as Markdown
          </span>
        )}
        <Button variant="danger" className="ml-auto py-1" onClick={onDelete} aria-label="Delete report">
          <Trash2 className="size-3.5" />
        </Button>
      </div>
      {report.status === "error" ? (
        <ErrorBanner message={report.error ?? "The report failed"} />
      ) : (
        <Markdown>{report.content ?? ""}</Markdown>
      )}
    </div>
  );
}
