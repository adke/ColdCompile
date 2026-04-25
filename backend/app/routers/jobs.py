"""Jobs API: list, detail, run / re-run."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pypdf import PdfReader

from backend.core.job_store import clear_jobs, get_all_jobs, get_job
from backend.core.scraper_config import SCRAPER_CONFIG
from backend.core.state import OutreachState

from ..deps import get_pipeline
from ..schemas import JobStatus, RunAccepted, ScrapedJob
from ..services import settings_store
from ..services.pipeline import PipelineService
from ..services.scheduler_service import _load_contacted, _save_contacted

logger = logging.getLogger(__name__)

router = APIRouter()


def _decorate(job: dict, pipeline: PipelineService) -> dict:
    decorated = dict(job)
    run_id = pipeline.active_run_for_job(job["id"])
    if run_id:
        decorated["run_id"] = run_id
    return decorated


def _matches(job: dict, status: Optional[str], q: Optional[str]) -> bool:
    if status and job.get("status") != status:
        return False
    if q:
        needle = q.lower()
        haystack = " ".join(str(job.get(k, "")) for k in ("company", "title", "location"))
        lead = job.get("lead") or {}
        haystack = f"{haystack} {lead.get('email', '')} {lead.get('name', '')}"
        if needle not in haystack.lower():
            return False
    return True


@router.get("", response_model=list[ScrapedJob])
def list_jobs(
    status: Optional[JobStatus] = Query(default=None),
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=500, le=5000),
    pipeline: PipelineService = Depends(get_pipeline),
):
    jobs = [j for j in get_all_jobs() if _matches(j, status, q)][:limit]
    return [_decorate(j, pipeline) for j in jobs]


@router.delete("", status_code=200)
def delete_all_jobs():
    """Clear every job from the store."""
    count = clear_jobs()
    return {"deleted": count}


@router.get("/{job_id}", response_model=ScrapedJob)
def get_single_job(job_id: str, pipeline: PipelineService = Depends(get_pipeline)):
    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return _decorate(job, pipeline)


def _load_resume_text() -> str:
    path = settings_store.resume_path()
    if not path.exists():
        raise HTTPException(
            status_code=400,
            detail=f"Resume PDF not found at {path}. Upload one via Settings.",
        )
    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)[:8000]


@router.post("/{job_id}/run", response_model=RunAccepted, status_code=202)
async def run_job(
    job_id: str, pipeline: PipelineService = Depends(get_pipeline)
):
    if pipeline.active_run_for_job(job_id):
        raise HTTPException(status_code=409, detail="job is already running")
    if pipeline.is_busy():
        raise HTTPException(status_code=409, detail="another pipeline is busy")

    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")

    resume_text = _load_resume_text()
    contacted = _load_contacted()
    prev_emails = [
        c.get("email")
        for c in contacted.get(job.get("company", ""), [])
        if c.get("email")
    ]

    target_role = SCRAPER_CONFIG.get("target_role", "University Recruiter")

    initial_state: OutreachState = {
        "company_name": job.get("company", ""),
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

    async def _run_and_persist():
        try:
            await pipeline.run(
                initial_state,
                job_id=job_id,
                trigger="manual",
                contacted=contacted,
            )
        except Exception as e:  # pragma: no cover
            logger.exception("[jobs] manual run failed: %s", e)
        finally:
            _save_contacted(contacted)

    task = asyncio.create_task(_run_and_persist())
    await asyncio.sleep(0.05)

    run_id = pipeline.active_run_for_job(job_id) or ""
    if not run_id and task.done():
        raise HTTPException(status_code=500, detail="failed to start pipeline")
    return RunAccepted(run_id=run_id, job_id=job_id)
