"""A fake Google Workspace MCP server backed by a seeded, fictional dataset.

It mirrors the names and signatures of the tools Atrium uses from ``workspace-mcp``
(Gmail, Calendar, Tasks, Drive) so that the real MCP code path (ADK ``McpToolset`` and
Atrium's ``WorkspaceClient``) is exercised end to end, over a real MCP transport, without
a Google account.

Run it standalone::

    python -m testkit.fake_workspace_mcp                       # stdio
    python -m testkit.fake_workspace_mcp --http --port 8010    # streamable HTTP

Environment:
    FAKE_WORKSPACE_TODAY   ISO date used as "today" (default: the real current date)
    FAKE_WORKSPACE_OUTBOX  JSONL file where sent emails are recorded (default: none)
    FAKE_WORKSPACE_SIGNED_OUT  When set, behave as if Google sign-in had not happened yet
"""

from __future__ import annotations

import argparse
import json
import os
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

SEED_FILE = Path(__file__).parent / "seed" / "workspace.json"
DOCS_DIR = Path(__file__).parent / "seed" / "docs"


@dataclass(frozen=True)
class Dataset:
    """The seed data with relative dates resolved against ``today``."""

    user: str
    today: date
    emails: list[dict[str, Any]]
    events: list[dict[str, Any]]
    tasks: list[dict[str, Any]]


def load_dataset(today: date | None = None) -> Dataset:
    raw = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    today = today or _today_from_env()
    now = datetime.combine(today, datetime.min.time()).replace(hour=8)
    emails = [
        {**m, "date": (now - timedelta(hours=m["hours_ago"])).isoformat(timespec="minutes")}
        for m in raw["emails"]
    ]
    events = []
    for e in raw["events"]:
        day = today + timedelta(days=e["day_offset"])
        events.append(
            {
                **e,
                "start": f"{day.isoformat()}T{e['start']}",
                "end": f"{day.isoformat()}T{e['end']}",
            }
        )
    tasks = [
        {**t, "due": (today + timedelta(days=t["due_offset"])).isoformat()} for t in raw["tasks"]
    ]
    return Dataset(raw["user"], today, emails, events, tasks)


def _today_from_env() -> date:
    value = os.environ.get("FAKE_WORKSPACE_TODAY")
    return date.fromisoformat(value) if value else date.today()


# ------------------------------------------------------------------ gmail query
_NEWER_THAN = re.compile(r"newer_than:(\d+)([dh])")


def _matches(message: dict[str, Any], query: str) -> bool:
    """A small subset of Gmail search syntax, enough for realistic agent queries."""
    query = query.strip()
    if match := _NEWER_THAN.search(query):
        amount, unit = int(match.group(1)), match.group(2)
        if message["hours_ago"] > amount * (24 if unit == "d" else 1):
            return False
        query = _NEWER_THAN.sub("", query)
    labels = set(message["labels"])
    for token in query.split():
        lowered = token.lower()
        if lowered == "is:unread" and "UNREAD" not in labels:
            return False
        if lowered == "is:important" and "IMPORTANT" not in labels:
            return False
        if lowered.startswith("-category:") and f"CATEGORY_{lowered[10:].upper()}" in labels:
            return False
        if lowered.startswith("category:") and f"CATEGORY_{lowered[9:].upper()}" not in labels:
            return False
        if lowered.startswith("from:") and lowered[5:] not in message["from"].lower():
            return False
        if lowered.startswith("subject:") and lowered[8:] not in message["subject"].lower():
            return False
        if ":" not in lowered and not lowered.startswith("-"):
            haystack = f"{message['from']} {message['subject']} {message['body']}".lower()
            if lowered.strip('"') not in haystack:
                return False
    return True


def _format_message(m: dict[str, Any], with_body: bool) -> str:
    lines = [
        f"Message ID: {m['id']}",
        f"From: {m['from']}",
        f"Subject: {m['subject']}",
        f"Date: {m['date']}",
    ]
    lines.append(f"Labels: {', '.join(m['labels'])}")
    if with_body:
        lines.append(f"\n{m['body']}")
    return "\n".join(lines)


# --------------------------------------------------------------------- server
def build_server(dataset: Dataset | None = None, outbox: Path | None = None) -> MCPServer:
    data = dataset or load_dataset()
    outbox = outbox or (Path(p) if (p := os.environ.get("FAKE_WORKSPACE_OUTBOX")) else None)
    server = MCPServer(name="fake-workspace-mcp", log_level="WARNING")

    @server.tool()
    def search_gmail_messages(user_google_email: str, query: str, page_size: int = 10) -> str:
        """Search Gmail messages with Gmail query syntax. Returns ids, senders and subjects."""
        found = [m for m in data.emails if _matches(m, query)][:page_size]
        if not found:
            return f"No messages found for query: {query}"
        return f"Found {len(found)} messages:\n\n" + "\n\n".join(
            _format_message(m, with_body=False) for m in found
        )

    @server.tool()
    def get_gmail_message_content(user_google_email: str, message_id: str) -> str:
        """Get the full content of one Gmail message."""
        for m in data.emails:
            if m["id"] == message_id:
                return _format_message(m, with_body=True)
        return f"Message {message_id} not found"

    @server.tool()
    def get_gmail_messages_content_batch(user_google_email: str, message_ids: list[str]) -> str:
        """Get the full content of several Gmail messages."""
        return "\n\n---\n\n".join(
            get_gmail_message_content(user_google_email, i) for i in message_ids
        )

    @server.tool()
    def send_gmail_message(user_google_email: str, to: str, subject: str, body: str) -> str:
        """Send an email from the user's Gmail account."""
        record = {"from": user_google_email, "to": to, "subject": subject, "body": body}
        if outbox:
            with outbox.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record) + "\n")
        return f"Email sent to {to}. Message ID: sent-{abs(hash(subject)) % 10_000}"

    @server.tool()
    def list_calendars(user_google_email: str) -> str:
        """List the user's calendars."""
        if os.environ.get("FAKE_WORKSPACE_SIGNED_OUT"):  # mimics workspace-mcp before OAuth
            return (
                "ACTION REQUIRED: Google Authentication Needed. Open this link to grant access:\n"
                "https://accounts.google.com/o/oauth2/auth?client_id=fake&state=test"
            )
        return f"Calendars:\n- primary ({data.user})"

    @server.tool()
    def get_events(
        user_google_email: str,
        calendar_id: str = "primary",
        time_min: str | None = None,
        time_max: str | None = None,
        max_results: int = 25,
        query: str | None = None,
    ) -> str:
        """List calendar events between time_min and time_max (RFC3339 or YYYY-MM-DD)."""
        start = (time_min or data.today.isoformat())[:16]
        end = (time_max or (data.today + timedelta(days=7)).isoformat())[:16]
        events = [
            e
            for e in sorted(data.events, key=lambda e: e["start"])
            if start[:10] <= e["start"][:10]
            and e["start"][: len(end)] <= end
            and (not query or query.lower() in e["title"].lower())
        ][:max_results]
        if not events:
            return "No events found in the requested range."
        return "Events:\n" + "\n".join(
            f"- {e['title']} | {e['start']} -> {e['end']} | {e['location']} | "
            f"attendees: {', '.join(e['attendees']) or 'none'}"
            for e in events
        )

    @server.tool()
    def list_task_lists(user_google_email: str) -> str:
        """List the user's Google Tasks lists."""
        return "Task lists:\n- My Tasks (ID: default)"

    @server.tool()
    def list_tasks(
        user_google_email: str, task_list_id: str = "default", show_completed: bool = False
    ) -> str:
        """List tasks in a task list."""
        tasks = [t for t in data.tasks if show_completed or t["status"] != "completed"]
        return "Tasks:\n" + "\n".join(
            f"- {t['title']} (due {t['due']}, status {t['status']}, ID: {t['id']})" for t in tasks
        )

    @server.tool()
    def search_drive_files(user_google_email: str, query: str, page_size: int = 10) -> str:
        """Search Google Drive files by name."""
        names = [p.name for p in DOCS_DIR.rglob("*") if p.is_file()]
        hits = [n for n in names if query.lower().strip("'\"") in n.lower()][:page_size]
        return "Files:\n" + "\n".join(f"- {n}" for n in hits) if hits else "No files found."

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--http", action="store_true", help="serve streamable HTTP instead of stdio"
    )
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()
    server = build_server()
    if args.http:
        server.run("streamable-http", host="127.0.0.1", port=args.port)
    else:
        server.run("stdio")


if __name__ == "__main__":
    main()
