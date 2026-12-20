import clsx from "clsx";
import { FolderSearch, MessagesSquare, Newspaper, Settings2, type LucideIcon } from "lucide-react";
import { Link, Outlet, useLocation } from "react-router-dom";

const NAV: { to: string; label: string; icon: LucideIcon; active: (path: string) => boolean }[] = [
  { to: "/chat", label: "Chat", icon: MessagesSquare, active: (p) => p.startsWith("/chat") },
  { to: "/reports", label: "Daily reports", icon: Newspaper, active: (p) => p.startsWith("/reports") },
  { to: "/knowledge", label: "Knowledge", icon: FolderSearch, active: (p) => p.startsWith("/knowledge") },
  { to: "/settings", label: "Settings", icon: Settings2, active: (p) => p.startsWith("/settings") },
];

export function Layout() {
  const { pathname } = useLocation();
  return (
    <div className="flex h-full">
      <aside className="flex w-60 shrink-0 flex-col border-r border-line bg-panel">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <img src="/favicon.svg" alt="" className="size-7" />
          <span className="text-lg font-semibold tracking-tight text-white">Atrium</span>
        </div>
        <nav aria-label="Main" className="flex flex-col gap-1 px-3">
          {NAV.map(({ to, label, icon: Icon, active }) => (
            <Link
              key={to}
              to={to}
              aria-current={active(pathname) ? "page" : undefined}
              className={clsx(
                "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                active(pathname) ? "bg-elevated text-white" : "text-muted hover:bg-elevated/60 hover:text-slate-200",
              )}
            >
              <Icon className="size-4" aria-hidden />
              {label}
            </Link>
          ))}
        </nav>
        <p className="mt-auto px-5 py-4 text-xs text-muted">Runs locally · your data stays on this machine</p>
      </aside>
      <main className="flex min-w-0 flex-1 flex-col">
        <Outlet />
      </main>
    </div>
  );
}
