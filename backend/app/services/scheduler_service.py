"""In-process scheduler that drives scrape + pipeline cycles.

Lives for the life of the FastAPI process. Use `start()` / `stop()` to control
the recurring loop and `trigger()` to run one cycle immediately.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, timezone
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
        logger.warning("[scheduler] Failed to read contacted.json: %s", e)
        return {}


def _save_contacted(contacted: dict) -> None:
    CONTACTED_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONTACTED_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(contacted, indent=2))
    tmp.replace(CONTACTED_PATH)


class SchedulerService:
    HEARTBEAT_SECONDS = 5

    def __init__(self, bus: EventBus, pipeline_service: PipelineService) -> None:
        self.bus = bus
        self.pipeline = pipeline_service
        self._running = False
        self._cycle_task: Optional[asyncio.Task] = None
        self._loop_task: Optional[asyncio.Task] = None
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._next_run_at: Optional[datetime] = None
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
        self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())
        if settings_store.should_auto_start():
            await self.start()

    async def shutdown(self) -> None:
        await self.stop()
        if self._heartbeat_task:
            self._heartbeat_task.cancel()
            try:
                await self._heartbeat_task
            except asyncio.CancelledError:
                pass
            self._heartbeat_task = None

    async def start(self) -> bool:
        if self._running:
            return False
        self._running = True
        self._loop_task = asyncio.create_task(self._loop())
        self._publish_state()
        logger.info("[scheduler] started")
        return True

    async def stop(self) -> bool:
        if not self._running and self._loop_task is None:
            return False
        self._running = False
        self._next_run_at = None
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            self._loop_task = None
        self._publish_state()
        logger.info("[scheduler] stopped")
        return True

    async def trigger(self) -> dict:
        """Run a single cycle right now, regardless of schedule state."""
        if self._cycle_task and not self._cycle_task.done():
            raise RuntimeError("a cycle is already running")
        self._cycle_task = asyncio.create_task(self._run_cycle(manual=True))
        return await self._cycle_task

    # ---- Public queries -----------------------------------------------------
    def state(self) -> dict:
        seconds = None
        if self._next_run_at:
            delta = (self._next_run_at - _now()).total_seconds()
            seconds = max(0, int(delta))
        return {
            "running": self._running,
            "secondsUntilNextRun": seconds,
            "lastCycleAt": self._last_cycle_at.isoformat() if self._last_cycle_at else None,
            "lastCycle": self._last_cycle_stats,
            "currentCycle": self._current_cycle,
        }

    def reload_resume(self) -> None:
        self._resume_text = ""
        self._resume_loaded_from = None

    # ---- Internals ----------------------------------------------------------
    async def _heartbeat_loop(self) -> None:
        try:
            while True:
                self._publish_state()
                await asyncio.sleep(self.HEARTBEAT_SECONDS)
        except asyncio.CancelledError:
            return

    def _publish_state(self) -> None:
        event = {"type": "scheduler_heartbeat", **self.state()}
        self.bus.publish(GLOBAL_TOPIC, event)

    async def _loop(self) -> None:
        try:
            while self._running:
                try:
                    await self._run_cycle(manual=False)
                except Exception as e:
                    logger.exception("[scheduler] cycle crashed: %s", e)
                if not self._running:
                    break
                interval_minutes = int(SCRAPER_CONFIG.get("interval_minutes", 30))
                interval_sec = max(1, interval_minutes * 60)
                self._next_run_at = _now() + timedelta(seconds=interval_sec)
                self._publish_state()
                deadline = time.monotonic() + interval_sec
                while self._running and time.monotonic() < deadline:
                    await asyncio.sleep(1)
        except asyncio.CancelledError:
            return
        finally:
            self._next_run_at = None

    def _load_resume_text(self) -> str:
        resume_path = settings_store.resume_path()
        path_str = str(resume_path)
        if self._resume_text and self._resume_loaded_from == path_str:
            return self._resume_text
        if not resume_path.exists():
            logger.warning("[scheduler] Resume PDF not found at %s", resume_path)
            self._resume_text = ""
            self._resume_loaded_from = path_str
            return ""
        reader = PdfReader(str(resume_path))
        text = "\n".join(page.extract_text() or "" for page in reader.pages)
        self._resume_text = text[:8000]
        self._resume_loaded_from = path_str
        return self._resume_text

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

        raw_jobs: list[dict] = await asyncio.to_thread(scrape_new_grad_jobs)
        max_per_cycle = int(SCRAPER_CONFIG.get("max_jobs_per_cycle", 10))
        capped_jobs = raw_jobs[:max_per_cycle]
        logger.info(
            "[scheduler] Scraped %d raw jobs, capping to %d for this cycle",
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
        trigger = "manual" if manual else "scheduler"

        for job in new_jobs:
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
                logger.exception("[scheduler] pipeline error on %s: %s", job.get("company"), e)
                stats["failed"] += 1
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
            if not self._running and not manual:
                break

        stored = cycles_store.record({**stats, "timestamp": started_at.isoformat()})
        self._last_cycle_at = started_at
        self._last_cycle_stats = stored

        self.bus.publish(GLOBAL_TOPIC, {
            "type": "cycle_complete",
            "cycle": cycle,
            "stats": stored,
            "manual": manual,
        })
        self._publish_state()
        return stored
