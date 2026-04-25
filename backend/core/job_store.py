import hashlib
import json
import logging
import os
from datetime import datetime, timezone

from .paths import JOB_STORE_PATH

logger = logging.getLogger(__name__)

STORE_PATH = str(JOB_STORE_PATH)


def _job_id(job: dict) -> str:
    """Deterministic hash from company + title + job_url for dedup."""
    raw = f"{job.get('company', '')}|{job.get('title', '')}|{job.get('job_url', '')}"
    return hashlib.sha256(raw.lower().strip().encode()).hexdigest()[:16]


def _load_store() -> dict:
    if os.path.exists(STORE_PATH):
        try:
            with open(STORE_PATH) as f:
                return json.load(f)
        except (json.JSONDecodeError, KeyError):
            logger.warning("[job_store] Corrupt store file, starting fresh")
    return {"jobs": {}}


def _save_store(store: dict) -> None:
    with open(STORE_PATH, "w") as f:
        json.dump(store, f, indent=2)


def add_jobs(jobs: list[dict]) -> list[dict]:
    """Add jobs to the store, returning only genuinely new ones (not previously seen)."""
    store = _load_store()
    new_jobs: list[dict] = []

    for job in jobs:
        jid = _job_id(job)
        if jid in store["jobs"]:
            continue

        entry = {
            **job,
            "id": jid,
            "scraped_at": datetime.now(timezone.utc).isoformat(),
            "status": "new",
            "lead": None,
            "email_subject": "",
        }
        store["jobs"][jid] = entry
        new_jobs.append(entry)

    _save_store(store)
    logger.info("[job_store] Added %d new jobs (%d total in store)", len(new_jobs), len(store["jobs"]))
    return new_jobs


def update_status(job_id: str, status: str, **extra) -> None:
    """Update the status (and optional extra fields) for a stored job."""
    store = _load_store()
    if job_id not in store["jobs"]:
        logger.warning("[job_store] Job %s not found in store", job_id)
        return

    store["jobs"][job_id]["status"] = status
    for key, value in extra.items():
        store["jobs"][job_id][key] = value
    _save_store(store)


def get_summary() -> dict:
    """Return aggregate stats for terminal display."""
    store = _load_store()
    jobs = store.get("jobs", {})
    counts = {"total": 0, "new": 0, "processing": 0, "drafted": 0, "skipped": 0, "failed": 0}
    for entry in jobs.values():
        counts["total"] += 1
        status = entry.get("status", "new")
        if status in counts:
            counts[status] += 1
    return counts


def get_recent_jobs(limit: int = 50) -> list[dict]:
    """Return the most recently scraped jobs, newest first."""
    store = _load_store()
    jobs = list(store.get("jobs", {}).values())
    jobs.sort(key=lambda j: j.get("scraped_at", ""), reverse=True)
    return jobs[:limit]


def get_all_jobs() -> list[dict]:
    """Return every stored job, newest first."""
    return get_recent_jobs(limit=10_000)


def get_job(job_id: str) -> dict | None:
    store = _load_store()
    return store.get("jobs", {}).get(job_id)


def clear_jobs() -> int:
    """Delete all jobs from the store. Returns the number of jobs removed."""
    store = _load_store()
    count = len(store.get("jobs", {}))
    store["jobs"] = {}
    _save_store(store)
    logger.info("[job_store] Cleared %d jobs from store", count)
    return count
