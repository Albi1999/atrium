"""Composition root: builds every service once and wires them together."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from google.adk.sessions import DatabaseSessionService

from atrium.agents.report import build_report_workflow
from atrium.agents.team import build_coordinator
from atrium.config import Settings
from atrium.db import Database
from atrium.rag.embeddings import EmbedFn, make_embedder
from atrium.rag.knowledge import KnowledgeBase
from atrium.services.chat import ChatService
from atrium.services.reports import ReportService
from atrium.services.scheduler import build_scheduler
from atrium.tools.workspace import WorkspaceClient

logger = logging.getLogger(__name__)


@dataclass
class Container:
    settings: Settings
    db: Database
    knowledge: KnowledgeBase
    workspace: WorkspaceClient
    chat: ChatService
    reports: ReportService
    scheduler: AsyncIOScheduler

    @classmethod
    def build(cls, settings: Settings, embed: EmbedFn | None = None) -> Container:
        db = Database(settings.database_path)
        knowledge = KnowledgeBase(db, settings, embed or make_embedder(settings.embedding_model))
        workspace = WorkspaceClient(settings)
        chat = ChatService(
            agent=build_coordinator(settings, knowledge),
            sessions=DatabaseSessionService(db_url=settings.sessions_db_url),
            user_id=settings.user_id,
        )
        reports = ReportService(settings, db, build_report_workflow(settings), knowledge, workspace)
        scheduler = build_scheduler(settings, reports)
        return cls(settings, db, knowledge, workspace, chat, reports, scheduler)

    async def start(self) -> None:
        self.scheduler.start()

    async def stop(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
        await self.reports.aclose()
        await self.workspace.close()
        self.db.close()
