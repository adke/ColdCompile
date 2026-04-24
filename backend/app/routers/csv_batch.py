"""CSV-driven batch runs (mirrors the old `main.py` behavior, exposed as HTTP)."""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import secrets
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from backend.core.state import OutreachState

from ..deps import get_pipeline
from ..schemas import CsvRunAccepted, CsvTarget, LastCsvRun
from ..services import settings_store
from ..services.bus import GLOBAL_TOPIC
from ..services.pipeline import PipelineService
from ..services.scheduler_service import _load_contacted, _save_contacted

logger = logging.getLogger(__name__)

router = APIRouter()


class CsvRunBody(BaseModel):
    rows: list[CsvTarget] = Field(default_factory=list)


def _parse_csv_bytes(data: bytes) -> list[CsvTarget]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    reader = csv.DictReader(io.StringIO(text))
    rows: list[CsvTarget] = []
    for row in reader:
        try:
            rows.append(
                CsvTarget(
                    company_name=(row.get("company_name") or "").strip(),
                    target_role=(row.get("target_role") or "").strip(),
                    domain=(row.get("domain") or "").strip(),
                )
            )
        except Exception:
            continue
    return [r for r in rows if r.company_name]


async def _resolve_rows(
    file: Optional[UploadFile], inline: Optional[CsvRunBody]
) -> list[CsvTarget]:
    if file is not None:
        contents = await file.read()
        rows = _parse_csv_bytes(contents)
    elif inline is not None:
        rows = list(inline.rows)
    else:
        rows = []
    if not rows:
        raise HTTPException(status_code=400, detail="no valid rows in upload")
    return rows


def _load_resume_text() -> str:
    from pypdf import PdfReader
    path = settings_store.resume_path()
    if not path.exists():
        raise HTTPException(
            status_code=400,
            detail=f"Resume PDF not found at {path}. Upload one via Settings.",
        )
    reader = PdfReader(str(path))
    return "\n".join(page.extract_text() or "" for page in reader.pages)[:8000]


@router.post("/run", response_model=CsvRunAccepted, status_code=202)
async def run_csv_batch(
    request: Request,
    file: Optional[UploadFile] = File(default=None),
    pipeline: PipelineService = Depends(get_pipeline),
):
    inline: Optional[CsvRunBody] = None
    if file is None:
        try:
            body = await request.json()
            inline = CsvRunBody.model_validate(body)
        except Exception:
            inline = None

    rows = await _resolve_rows(file, inline)
    if pipeline.is_busy():
        raise HTTPException(status_code=409, detail="another pipeline is busy")

    resume_text = _load_resume_text()
    batch_id = f"b_{secrets.token_hex(6)}"
    bus = request.app.state.bus
    app_state = request.app.state

    app_state.last_csv_run = LastCsvRun(
        batch_id=batch_id,
        started_at=datetime.now(timezone.utc).isoformat(),
        finished_at=None,
        total_rows=len(rows),
        drafted=0,
        skipped=0,
        failed=0,
    )

    bus.publish(GLOBAL_TOPIC, {
        "type": "csv_batch_start",
        "batch_id": batch_id,
        "rows": len(rows),
        "started_at": app_state.last_csv_run.started_at,
    })

    asyncio.create_task(
        _run_batch(app_state, bus, pipeline, rows, resume_text, batch_id)
    )
    return CsvRunAccepted(batch_id=batch_id, rows=len(rows))


async def _run_batch(app_state, bus, pipeline: PipelineService, rows, resume_text, batch_id):
    contacted = _load_contacted()
    stats = {"drafted": 0, "skipped": 0, "failed": 0}
    try:
        for i, row in enumerate(rows):
            prev_emails = [
                c.get("email")
                for c in contacted.get(row.company_name, [])
                if c.get("email")
            ]
            state: OutreachState = {
                "company_name": row.company_name,
                "target_role": row.target_role or "Engineering Manager",
                "company_context": "",
                "company_industry": "",
                "company_domain": row.domain,
                "lead": {"name": "", "email": "", "position": "", "source": ""},
                "status": "pending",
                "resume_text": resume_text,
                "selected_internship": "",
                "email_subject": "",
                "email_draft": "",
                "contacted_emails": prev_emails,
            }
            try:
                final = await pipeline.run(
                    state,
                    job_id=None,
                    trigger="csv",
                    contacted=contacted,
                )
            except Exception as e:
                logger.exception("[csv] row %d error: %s", i, e)
                stats["failed"] += 1
                continue

            s = final.get("status", "failed")
            if s == "drafted":
                stats["drafted"] += 1
            elif s in ("no_lead_found", "bounced"):
                stats["skipped"] += 1
            else:
                stats["failed"] += 1

            _save_contacted(contacted)

            bus.publish(GLOBAL_TOPIC, {
                "type": "csv_row_complete",
                "batch_id": batch_id,
                "row_index": i,
                "company": row.company_name,
                "status": s,
            })
    finally:
        finished_at = datetime.now(timezone.utc).isoformat()
        current = getattr(app_state, "last_csv_run", None)
        if current:
            app_state.last_csv_run = LastCsvRun(
                batch_id=batch_id,
                started_at=current.started_at,
                finished_at=finished_at,
                total_rows=current.total_rows,
                drafted=stats["drafted"],
                skipped=stats["skipped"],
                failed=stats["failed"],
            )
        bus.publish(GLOBAL_TOPIC, {
            "type": "csv_batch_complete",
            "batch_id": batch_id,
            "stats": stats,
            "finished_at": finished_at,
        })


@router.get("/state", response_model=Optional[LastCsvRun])
def csv_state(request: Request):
    return getattr(request.app.state, "last_csv_run", None)
