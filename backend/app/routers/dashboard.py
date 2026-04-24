"""Aggregated dashboard summary — one call powers the home page."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from backend.core import scraper_config as scraper_cfg
from backend.core.cache import run_stats
from backend.core.job_store import get_recent_jobs, get_summary

from ..deps import get_pipeline, get_scheduler
from ..schemas import (
    CycleStats,
    DashboardSummary,
    JobSummary,
    RunStatsModel,
    ScraperConfigModel,
    ScrapedJob,
    SchedulerState,
)
from ..services import cycles_store
from ..services.pipeline import PipelineService
from ..services.scheduler_service import SchedulerService, _load_contacted

router = APIRouter()


def _flat_recent_contacts(limit: int = 8) -> list[dict]:
    contacted = _load_contacted()
    flat: list[dict] = []
    for company, rows in contacted.items():
        for row in rows:
            flat.append({**row, "company": company})
    flat.sort(key=lambda r: (r.get("date") or ""), reverse=True)
    return flat[:limit]


@router.get("/summary", response_model=DashboardSummary)
def dashboard_summary(
    request: Request,
    scheduler: SchedulerService = Depends(get_scheduler),
    pipeline: PipelineService = Depends(get_pipeline),
):
    recent_jobs_raw = get_recent_jobs(limit=10)
    for j in recent_jobs_raw:
        active_run = pipeline.active_run_for_job(j["id"])
        if active_run:
            j["run_id"] = active_run

    timeline_raw = cycles_store.recent(limit=10)
    timeline = [
        CycleStats(
            cycle=row["cycle"],
            scraped=row.get("scraped", 0),
            **{"new": row.get("new", 0)},
            drafted=row.get("drafted", 0),
            timestamp=row.get("timestamp"),
        )
        for row in timeline_raw
    ]

    return DashboardSummary(
        runStats=RunStatsModel(**{k: int(v) for k, v in run_stats.items()}),
        jobSummary=JobSummary(**get_summary()),
        schedulerState=SchedulerState(**scheduler.state()),
        scraperConfig=ScraperConfigModel(**scraper_cfg.get_full_config()),
        lastCsvRun=getattr(request.app.state, "last_csv_run", None),
        cycleTimeline=timeline,
        recentJobs=[ScrapedJob(**j) for j in recent_jobs_raw],
        recentContacts=_flat_recent_contacts(),
    )
