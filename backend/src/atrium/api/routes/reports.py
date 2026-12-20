"""Daily report endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from atrium.api.deps import get_container
from atrium.container import Container
from atrium.services.scheduler import next_run

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("")
def list_reports(c: Container = Depends(get_container)) -> dict:
    return {
        "reports": c.reports.list_reports(),
        "running": c.reports.is_running,
        "next_run": next_run(c.scheduler),
    }


@router.post("", status_code=202)
async def generate_report(c: Container = Depends(get_container)) -> dict:
    if c.reports.is_running:
        raise HTTPException(409, "A report is already being generated")
    return {"id": c.reports.start("manual")}


@router.get("/{report_id}")
def get_report(report_id: int, c: Container = Depends(get_container)) -> dict:
    report = c.reports.get_report(report_id)
    if report is None:
        raise HTTPException(404, "Report not found")
    return report


@router.delete("/{report_id}", status_code=204)
def delete_report(report_id: int, c: Container = Depends(get_container)) -> None:
    c.reports.delete_report(report_id)
