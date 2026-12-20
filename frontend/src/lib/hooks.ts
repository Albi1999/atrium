import { useCallback, useEffect, useRef, useState } from "react";

/** Load data from an async function, with optional polling while `poll` is truthy. */
export function useResource<T>(load: () => Promise<T>, poll?: (data: T | undefined) => number | false) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<string>();
  const loadRef = useRef(load);
  loadRef.current = load;

  const refresh = useCallback(async () => {
    try {
      setData(await loadRef.current());
      setError(undefined);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const interval = poll?.(data);
  useEffect(() => {
    if (!interval) return;
    const timer = setInterval(() => void refresh(), interval);
    return () => clearInterval(timer);
  }, [interval, refresh]);

  return { data, error, refresh, setData };
}

export function formatRelative(date: Date, now = new Date()): string {
  const seconds = Math.round((now.getTime() - date.getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return date.toLocaleDateString();
}

/** SQLite `datetime('now')` values are UTC without a zone marker. */
export function parseUtc(value: string): Date {
  return new Date(/[zZ]|[+-]\d\d:\d\d$/.test(value) ? value : `${value.replace(" ", "T")}Z`);
}

const AGENT_LABELS: Record<string, string> = {
  workspace_agent: "Google Workspace agent",
  files_agent: "Local files agent",
};

export function toolLabel(name: string): string {
  return AGENT_LABELS[name] ?? name.replace(/_/g, " ");
}
