"""In-process cycle service that drives scrape + pipeline cycles.

Lives for the life of the FastAPI process. Use `trigger()` to run one cycle
immediately.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional

from pypdf import PdfReader

from backend.core.job_scraper import scrape_new_grad_jobs
from backend.core.job_store import add_jobs
from backend.core.paths import CONTACTED_PATH, ensure_dirs
from backend.core.scraper_config import SCRAPER_CONFIG
from backend.core.state import OutreachState

from . import cycles_store, settings_store
from .bus import GLOBAL_TOPIC, EventBus
from .pipeline import PipelineService

logger = logging.getLogger(__name__)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _load_contacted() -> dict:
    if not CONTACTED_PATH.exists():
        return {}
    try:
        return json.loads(CONTACTED_PATH.read_text())
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("[cycle] Failed to read contacted.json: %s", e)
        return {}


def _save_contacted(contacted: dict) -> None:
    CONTACTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONTACTED_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(contacted, indent=2))
    tmp.replace(CONTACTED_PATH)


class CycleService:
    def __init__(self, bus: EventBus, pipeline_service: PipelineService) -> None:
        self.bus = bus
        self.pipeline = pipeline_service
        self._cycle_task: Optional[asyncio.Task] = None
        self._last_cycle_at: Optional[datetime] = None
        self._last_cycle_stats: Optional[dict] = None
        self._current_cycle = 0
        self._resume_text = ""
        self._resume_loaded_from: Optional[str] = None

    # ---- Lifecycle ----------------------------------------------------------
    async def startup(self) -> None:
        ensure_dirs()
        self._current_cycle = len(cycles_store.recent(limit=1_000))
        self._last_cycle_stats = cycles_store.last()
        if self._last_cycle_stats and self._last_cycle_stats.get("timestamp"):
            try:
                self._last_cycle_at = datetime.fromisoformat(self._last_cycle_stats["timestamp"])
            except ValueError:
                self._last_cycle_at = None
        await asyncio.to_thread(self._load_resume_text)

    async def shutdown(self) -> None:
        if self._cycle_task and not self._cycle_task.done():
            self._cycle_task.cancel()
            try:
                await self._cycle_task
            except asyncio.CancelledError:
                pass

    async def trigger(self) -> dict:
        """Run a single cycle right now."""
        if self._cycle_task and not self._cycle_task.done():
            raise RuntimeError("a cycle is already running")
        self._cycle_task = asyncio.create_task(self._run_cycle(manual=True))
        return await self._cycle_task

    def start(self, *, manual: bool = True) -> dict:
        """Start a cycle in the background and return the current service state."""
        if self._cycle_task and not self._cycle_task.done():
            raise RuntimeError("a cycle is already running")
        self._cycle_task = asyncio.create_task(self._run_cycle(manual=manual))
        return self.state()

    # ---- Public queries -----------------------------------------------------
    def state(self) -> dict:
        return {
            "lastCycleAt": self._last_cycle_at.isoformat() if self._last_cycle_at else None,
            "lastCycle": self._last_cycle_stats,
            "currentCycle": self._current_cycle,
        }

    def reload_resume(self) -> None:
        self._resume_text = ""
        self._resume_loaded_from = None

    # ---- Internals ----------------------------------------------------------
    def _load_resume_text(self) -> str:
        resume_path = settings_store.resume_path()
        path_str = str(resume_path)
        if self._resume_text and self._resume_loaded_from == path_str:
            return self._resume_text
        if not resume_path.exists():
            logger.warning("[cycle] Resume PDF not found at %s", resume_path)
            self._resume_text = ""
            self._resume_loaded_from = path_str
            return ""
        reader = PdfReader(str(resume_path))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        self._resume_text = text[:8000]
        self._resume_loaded_from = path_str
        return self._resume_text

    def _publish_cycle_progress(
        self,
        *,
        cycle: int,
        manual: bool,
        phase: str,
        completed: int,
        total: int,
        stats: dict,
        current_job: Optional[dict] = None,
        latest_job: Optional[dict] = None,
        latest_status: Optional[str] = None,
    ) -> None:
        event = {
            "type": "cycle_progress",
            "cycle": cycle,
            "manual": manual,
            "phase": phase,
            "completed": completed,
            "total": total,
            "scraped": int(stats.get("scraped", 0)),
            "new": int(stats.get("new", total)),
            "drafted": int(stats.get("drafted", 0)),
            "no_lead": int(stats.get("no_lead", 0)),
            "bounced": int(stats.get("bounced", 0)),
            "skipped": int(stats.get("no_lead", 0)) + int(stats.get("bounced", 0)),
            "failed": int(stats.get("failed", 0)),
        }
        if current_job:
            event["current_job_id"] = current_job.get("id")
            event["current_company"] = current_job.get("company")
        if latest_job:
            event["latest_job_id"] = latest_job.get("id")
            event["latest_company"] = latest_job.get("company")
        if latest_status:
            event["latest_status"] = latest_status
        self.bus.publish(GLOBAL_TOPIC, event)

    async def _run_cycle(self, *, manual: bool) -> dict:
        self._current_cycle += 1
        cycle = self._current_cycle
        started_at = _now()

        self.bus.publish(GLOBAL_TOPIC, {
            "type": "cycle_start",
            "cycle": cycle,
            "started_at": started_at.isoformat(),
            "manual": manual,
        })

        self._publish_cycle_progress(
            cycle=cycle,
            manual=manual,
            phase="scraping",
            completed=0,
            total=0,
            stats={},
        )

        raw_jobs: list[dict] = await asyncio.to_thread(scrape_new_grad_jobs)
        max_per_cycle = int(SCRAPER_CONFIG.get("max_jobs_per_cycle", 10))
        capped_jobs = raw_jobs[:max_per_cycle]
        logger.info(
            "[cycle] Scraped %d raw jobs, capping to %d for this cycle",
            len(raw_jobs), len(capped_jobs),
        )
        new_jobs: list[dict] = await asyncio.to_thread(add_jobs, capped_jobs)
        for job in new_jobs:
            self.bus.publish(GLOBAL_TOPIC, {"type": "job_created", "job": job})

        contacted = await asyncio.to_thread(_load_contacted)
        resume_text = await asyncio.to_thread(self._load_resume_text)

        stats: dict[str, int] = {
            "cycle": cycle,
            "scraped": len(raw_jobs),
            "new": len(new_jobs),
            "drafted": 0,
            "no_lead": 0,
            "bounced": 0,
            "failed": 0,
        }

        target_role = SCRAPER_CONFIG.get("target_role", "University Recruiter")
        trigger = "manual" if manual else "scraper"
        self._publish_cycle_progress(
            cycle=cycle,
            manual=manual,
            phase="running" if new_jobs else "complete",
            completed=0,
            total=len(new_jobs),
            stats=stats,
            current_job=new_jobs[0] if new_jobs else None,
        )

        for index, job in enumerate(new_jobs, start=1):
            prev_emails = [c.get("email") for c in contacted.get(job["company"], []) if c.get("email")]
            initial_state: OutreachState = {
                "company_name": job["company"],
                "target_role": target_role,
                "company_context": "",
                "company_industry": "",
                "company_domain": job.get("company_domain", ""),
                "lead": {"name": "", "email": "", "position": "", "source": ""},
                "status": "pending",
                "resume_text": resume_text,
                "selected_internship": "",
                "email_subject": "",
                "email_draft": "",
                "contacted_emails": prev_emails,
                "job_title": job.get("title", ""),
                "job_url": job.get("job_url", ""),
                "job_description": job.get("description", ""),
            }
            try:
                final = await self.pipeline.run(
                    initial_state,
                    job_id=job["id"],
                    trigger=trigger,
                    contacted=contacted,
                )
            except Exception as e:
                logger.exception("[cycle] pipeline error on %s: %s", job.get("company"), e)
                stats["failed"] += 1
                self._publish_cycle_progress(
                    cycle=cycle,
                    manual=manual,
                    phase="complete" if index == len(new_jobs) else "running",
                    completed=index,
                    total=len(new_jobs),
                    stats=stats,
                    current_job=new_jobs[index] if index < len(new_jobs) else None,
                    latest_job=job,
                    latest_status="failed",
                )
                continue

            status = final.get("status", "failed")
            if status == "drafted":
                stats["drafted"] += 1
            elif status == "no_lead_found":
                stats["no_lead"] += 1
            elif status == "bounced":
                stats["bounced"] += 1
            else:
                stats["failed"] += 1

            await asyncio.to_thread(_save_contacted, contacted)
            self._publish_cycle_progress(
                cycle=cycle,
                manual=manual,
                phase="complete" if index == len(new_jobs) else "running",
                completed=index,
                total=len(new_jobs),
                stats=stats,
                current_job=new_jobs[index] if index < len(new_jobs) else None,
                latest_job=job,
                latest_status=status,
            )

        stored = cycles_store.record({**stats, "timestamp": started_at.isoformat()})
        self._last_cycle_at = started_at
        self._last_cycle_stats = stored

        self.bus.publish(GLOBAL_TOPIC, {
            "type": "cycle_complete",
            "cycle": cycle,
            "stats": stored,
            "manual": manual,
        })
        return stored
