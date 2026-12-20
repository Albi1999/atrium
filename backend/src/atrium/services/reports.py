"""Daily report generation, storage and delivery (in-app, Markdown export, email)."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.adk.workflow import Workflow
from google.genai import types

from atrium.config import Settings
from atrium.db import Database
from atrium.rag.knowledge import KnowledgeBase
from atrium.tools.workspace import WorkspaceClient

logger = logging.getLogger(__name__)

APP_NAME = "atrium-report"
Trigger = Literal["scheduled", "manual"]


class ReportService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        workflow: Workflow,
        kb: KnowledgeBase,
        workspace: WorkspaceClient,
    ) -> None:
        self._settings = settings
        self._db = db
        self._kb = kb
        self._workspace = workspace
        self._sessions = InMemorySessionService()
        self._runner = Runner(app_name=APP_NAME, node=workflow, session_service=self._sessions)
        self._lock = asyncio.Lock()
        self._tasks: set[asyncio.Task] = set()

    # -------------------------------------------------------------------- reads
    def list_reports(self, limit: int = 60) -> list[dict]:
        return self._db.query(
            "SELECT id, created_at, trigger, status, title, emailed, export_path, error "
            "FROM reports ORDER BY id DESC LIMIT ?",
            (limit,),
        )

    def get_report(self, report_id: int) -> dict | None:
        return self._db.query_one("SELECT * FROM reports WHERE id = ?", (report_id,))

    def delete_report(self, report_id: int) -> None:
        self._db.execute("DELETE FROM reports WHERE id = ?", (report_id,))

    @property
    def is_running(self) -> bool:
        return self._lock.locked()

    async def aclose(self) -> None:
        """Wait for in-flight reports so shutdown never cuts a delivery in half."""
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    # --------------------------------------------------------------- generation
    def start(self, trigger: Trigger) -> int:
        """Create a report row and generate it in the background. Returns its id."""
        report_id = self._db.execute(
            "INSERT INTO reports (trigger, status) VALUES (?, 'running')", (trigger,)
        )
        task = asyncio.create_task(self._generate(report_id))
        self._tasks.add(task)  # keep a reference so the task is not garbage-collected
        task.add_done_callback(self._tasks.discard)
        return report_id

    async def _generate(self, report_id: int) -> None:
        async with self._lock:
            try:
                content = await self._run_pipeline()
                title = _title_of(content)
                self._db.execute(
                    "UPDATE reports SET title = ?, content = ? WHERE id = ?",
                    (title, content, report_id),
                )
                # Delivery happens before the report is marked ready, so "ready" means
                # exported and (if enabled) emailed.
                await self._deliver(report_id, title, content)
                self._db.execute("UPDATE reports SET status = 'ready' WHERE id = ?", (report_id,))
            except Exception as exc:
                logger.exception("Report %s failed", report_id)
                self._db.execute(
                    "UPDATE reports SET status = 'error', error = ? WHERE id = ?",
                    (str(exc)[:1000], report_id),
                )

    async def _run_pipeline(self) -> str:
        zone = ZoneInfo(self._settings.timezone)
        now = datetime.now(zone)
        session = await self._sessions.create_session(
            app_name=APP_NAME,
            user_id=self._settings.user_id,
            state={
                "today": now.strftime("%A %d %B %Y"),
                "timezone": self._settings.timezone,
                "files_digest": self._files_digest(now),
            },
        )
        prompt = types.Content(role="user", parts=[types.Part(text="Prepare today's briefing.")])
        async for _ in self._runner.run_async(
            user_id=self._settings.user_id, session_id=session.id, new_message=prompt
        ):
            pass
        final = await self._sessions.get_session(
            app_name=APP_NAME, user_id=self._settings.user_id, session_id=session.id
        )
        await self._sessions.delete_session(
            app_name=APP_NAME, user_id=self._settings.user_id, session_id=session.id
        )
        report = (final.state.get("report") if final else None) or ""
        if not report.strip():
            raise RuntimeError("The report writer returned an empty report")
        return report.strip()

    def _files_digest(self, now: datetime) -> str:
        recent = self._kb.recently_modified(now - timedelta(days=1))
        if not recent:
            return "No local files changed in the last 24 hours."
        return "\n".join(f"- {Path(row['path']).name} ({row['path']})" for row in recent)

    # ----------------------------------------------------------------- delivery
    async def _deliver(self, report_id: int, title: str, content: str) -> None:
        export_path = self._export_markdown(report_id, content)
        self._db.execute(
            "UPDATE reports SET export_path = ? WHERE id = ?", (str(export_path), report_id)
        )
        if self._settings.report_email_enabled and self._workspace.enabled:
            recipient = self._settings.user_google_email
            if not recipient:
                logger.warning("REPORT_EMAIL_ENABLED is set but USER_GOOGLE_EMAIL is empty")
                return
            try:
                await self._workspace.send_email(recipient, f"Atrium · {title}", content)
                self._db.execute("UPDATE reports SET emailed = 1 WHERE id = ?", (report_id,))
            except Exception:
                logger.exception("Could not email report %s", report_id)

    def _export_markdown(self, report_id: int, content: str) -> Path:
        directory = self._settings.resolved_export_dir
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(ZoneInfo(self._settings.timezone)).strftime("%Y-%m-%d")
        path = directory / f"{stamp}-report-{report_id}.md"
        path.write_text(content + "\n", encoding="utf-8")
        return path


def _title_of(markdown: str) -> str:
    match = re.search(r"^#\s+(.+)$", markdown, flags=re.MULTILINE)
    return (match.group(1).strip() if match else markdown.strip().splitlines()[0])[:120]
