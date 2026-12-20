"""Schedules the daily report with APScheduler."""

from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger

from atrium.config import Settings
from atrium.services.reports import ReportService

logger = logging.getLogger(__name__)

JOB_ID = "daily-report"


def build_scheduler(settings: Settings, reports: ReportService) -> AsyncIOScheduler:
    tz = ZoneInfo(settings.timezone)
    scheduler = AsyncIOScheduler(timezone=tz)
    if settings.report_enabled:
        hour, minute = (int(part) for part in settings.report_time.split(":"))

        async def run_daily_report() -> None:  # coroutine -> runs on the event loop
            reports.start("scheduled")

        scheduler.add_job(
            run_daily_report,
            # The trigger needs its own timezone: without it APScheduler uses the host's,
            # which is UTC in containers, not the user's.
            CronTrigger(hour=hour, minute=minute, timezone=tz),
            id=JOB_ID,
            misfire_grace_time=3600,  # still run if the laptop wakes up within an hour
            coalesce=True,
        )
        logger.info("Daily report scheduled at %s (%s)", settings.report_time, settings.timezone)
    return scheduler


def next_run(scheduler: AsyncIOScheduler) -> str | None:
    job = scheduler.get_job(JOB_ID)
    return job.next_run_time.isoformat() if job and job.next_run_time else None
