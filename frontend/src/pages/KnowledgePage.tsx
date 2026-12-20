import { FolderPlus, FolderSearch, Loader2, RefreshCw, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge, Button, EmptyState, ErrorBanner, PageHeader } from "../components/ui";
import { api, ApiError, type Folder } from "../lib/api";
import { formatRelative, useResource } from "../lib/hooks";

const busy = (folders?: Folder[]) => folders?.some((f) => f.status === "pending" || f.status === "indexing");

export function KnowledgePage() {
  const folders = useResource(api.folders, (data) => (busy(data) ? 1500 : false));
  const [path, setPath] = useState("");
  const [error, setError] = useState<string>();

  const add = async (event: FormEvent) => {
    event.preventDefault();
    setError(undefined);
    try {
      await api.addFolder(path.trim());
      setPath("");
      await folders.refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not add the folder");
    }
  };

  const act = async (action: Promise<unknown>) => {
    await action;
    await folders.refresh();
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      <PageHeader
        title="Knowledge"
        subtitle="Folders Atrium can search and read. Files are indexed locally; nothing is uploaded except text sent to your embedding model."
      />
      <div className="flex-1 overflow-y-auto px-8 py-6">
        <form onSubmit={add} className="flex gap-2">
          <input
            aria-label="Folder path"
            value={path}
            onChange={(e) => setPath(e.target.value)}
            placeholder="/Users/you/Documents/notes"
            className="flex-1 rounded-lg border border-line bg-panel px-3 py-2 text-sm text-white outline-none placeholder:text-muted focus:border-indigo-500/60"
          />
          <Button type="submit" disabled={!path.trim()}>
            <FolderPlus className="size-4" /> Add folder
          </Button>
        </form>
        {(error || folders.error) && (
          <div className="mt-4">
            <ErrorBanner message={error ?? folders.error!} />
          </div>
        )}

        {folders.data && !folders.data.length ? (
          <EmptyState icon={<FolderSearch className="size-6" />} title="No folders yet">
            Add a folder of notes, documents or code. PDF, Word, Markdown, text and source files are supported.
          </EmptyState>
        ) : (
          <ul className="mt-6 divide-y divide-line rounded-xl border border-line bg-panel" aria-label="Indexed folders">
            {folders.data?.map((f) => (
              <li key={f.id} className="flex items-center gap-4 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-mono text-sm text-white">{f.path}</p>
                  <p className="mt-0.5 text-xs text-muted">
                    {f.file_count} files · {f.chunk_count} passages
                    {f.indexed_at && ` · indexed ${formatRelative(new Date(f.indexed_at))}`}
                  </p>
                  {f.error && <p className="mt-1 text-xs text-red-300">{f.error}</p>}
                </div>
                <FolderStatus folder={f} />
                <Button variant="ghost" aria-label={`Re-index ${f.path}`} onClick={() => void act(api.reindexFolder(f.id))}>
                  <RefreshCw className="size-4" />
                </Button>
                <Button variant="danger" aria-label={`Remove ${f.path}`} onClick={() => void act(api.removeFolder(f.id))}>
                  <Trash2 className="size-4" />
                </Button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

function FolderStatus({ folder }: { folder: Folder }) {
  switch (folder.status) {
    case "ready":
      return <Badge tone="green">ready</Badge>;
    case "error":
      return <Badge tone="red">error</Badge>;
    default:
      return (
        <Badge tone="indigo">
          <Loader2 className="size-3 animate-spin" aria-hidden /> indexing
        </Badge>
      );
  }
}
