"""Wraps LangGraph execution with event emission and persistence.

`PipelineService.run()` executes the traced graph in a worker thread, emits
start/complete events per node via the EventBus, then writes the final result
back into the job store (for scraper / manual re-runs) and `contacted.json`
(when a draft was created).
"""

from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import date, datetime, timezone
from typing import Any, Optional

from backend.core.graph import build_traced_graph
from backend.core.job_store import update_status
from backend.core.state import OutreachState

from .bus import GLOBAL_TOPIC, EventBus, run_topic

logger = logging.getLogger(__name__)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_run_id() -> str:
    return f"r_{secrets.token_hex(6)}"


def _map_pipeline_status(final_status: str) -> str:
    if final_status == "drafted":
        return "drafted"
    if final_status == "no_lead_found":
        return "no_lead_found"
    if final_status == "bounced":
        return "bounced"
    return "failed"


def _map_job_status(pipeline_status: str) -> str:
    return {
        "drafted": "drafted",
        "no_lead_found": "skipped",
        "bounced": "skipped",
        "failed": "failed",
    }.get(pipeline_status, "failed")


class PipelineService:
    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self._lock = asyncio.Lock()
        self._active: dict[str, dict] = {}
        self._by_job: dict[str, str] = {}

    # ---- Introspection used by routers -------------------------------------
    def is_busy(self) -> bool:
        return self._lock.locked()

    def active(self) -> list[dict]:
        return list(self._active.values())

    def active_run_for_job(self, job_id: str) -> Optional[str]:
        return self._by_job.get(job_id)

    # ---- Public entry points -----------------------------------------------
    async def run(
        self,
        initial_state: OutreachState,
        *,
        job_id: Optional[str] = None,
        trigger: str = "manual",
        contacted: Optional[dict] = None,
    ) -> dict:
        run_id = _make_run_id()
        company = initial_state.get("company_name", "?")
        metadata = {
            "run_id": run_id,
            "job_id": job_id,
            "trigger": trigger,
            "company": company,
            "started_at": _now(),
            "status": "running",
        }
        self._active[run_id] = metadata
        if job_id:
            self._by_job[job_id] = run_id

        topic = run_topic(run_id)
        start_event = {"type": "pipeline_start", **metadata}
        self.bus.publish(topic, start_event)
        self.bus.publish(GLOBAL_TOPIC, start_event)

        if job_id:
            update_status(job_id, "processing", run_id=run_id)
            self.bus.publish(GLOBAL_TOPIC, {
                "type": "job_updated",
                "id": job_id,
                "status": "processing",
                "run_id": run_id,
            })

        node_results: list[dict] = []

        def emit(event: dict) -> None:
            if event.get("type") == "node_complete":
                node_result: dict[str, Any] = {
                    "name": event["node"],
                    "status": event["status"],
                }
                if "duration_ms" in event:
                    node_result["duration_ms"] = event["duration_ms"]
                if event.get("note"):
                    node_result["note"] = event["note"]
                node_results.append(node_result)
            self.bus.publish_threadsafe(topic, event)

        try:
            async with self._lock:
                final_state = await asyncio.to_thread(
                    self._run_sync, initial_state, emit
                )
        except Exception as e:
            logger.exception("[pipeline] Run %s failed: %s", run_id, e)
            final_state = dict(initial_state) if isinstance(initial_state, dict) else {}
            final_state.setdefault("status", "failed")
            final_state["_error"] = str(e)

        final_status = final_state.get("status", "failed")
        pipeline_status = _map_pipeline_status(final_status)
        finished_at = _now()

        complete_event = {
            "type": "pipeline_complete",
            "run_id": run_id,
            "job_id": job_id,
            "trigger": trigger,
            "status": pipeline_status,
            "final_status": final_status,
            "finished_at": finished_at,
        }
        self.bus.publish(topic, complete_event)
        self.bus.publish(GLOBAL_TOPIC, complete_event)
        self.bus.close(topic)

        if job_id:
            await asyncio.to_thread(
                self._persist_job_result,
                job_id,
                final_state,
                node_results,
                pipeline_status,
            )
            self.bus.publish(GLOBAL_TOPIC, {
                "type": "job_updated",
                "id": job_id,
                "status": _map_job_status(pipeline_status),
            })

        if contacted is not None:
            _append_contacted(contacted, final_state, trigger)

        metadata.update({
            "finished_at": finished_at,
            "status": pipeline_status,
            "final_status": final_status,
            "node_results": node_results,
        })
        self._active.pop(run_id, None)
        if job_id:
            self._by_job.pop(job_id, None)
            # Clear run_id from job after a delay to allow reconnection
            await asyncio.sleep(2.0)
            await asyncio.to_thread(
                update_status, job_id, _map_job_status(pipeline_status), run_id=None
            )
        return final_state

    # ---- Internals ---------------------------------------------------------
    def _run_sync(self, initial_state: OutreachState, emit) -> dict:
        traced = build_traced_graph(emit)
        result = traced.invoke(initial_state)
        return result if isinstance(result, dict) else dict(initial_state)

    def _persist_job_result(
        self,
        job_id: str,
        final_state: dict,
        node_results: list[dict],
        pipeline_status: str,
    ) -> None:
        job_status = _map_job_status(pipeline_status)
        # Keep run_id in the job record so the frontend can reconnect to the SSE stream
        # if the user navigates back while the pipeline is still completing
        extras: dict[str, Any] = {
            "pipeline_status": pipeline_status,
            "node_results": node_results,
        }
        lead = final_state.get("lead") or {}
        if lead and lead.get("email"):
            extras["lead"] = lead
        if final_state.get("company_context"):
            extras["company_context"] = final_state["company_context"]
        if final_state.get("company_industry"):
            extras["company_industry"] = final_state["company_industry"]
        if final_state.get("selected_internship"):
            extras["selected_internship"] = final_state["selected_internship"]
        if final_state.get("email_subject"):
            extras["email_subject"] = final_state["email_subject"]
        if final_state.get("email_draft"):
            extras["email_body"] = final_state["email_draft"]
        if final_state.get("email_verification"):
            extras["email_verification"] = final_state["email_verification"]
        if final_state.get("gmail_draft_id"):
            extras["gmail_draft_id"] = final_state["gmail_draft_id"]
        update_status(job_id, job_status, **extras)


def _append_contacted(contacted: dict, final_state: dict, trigger: str) -> bool:
    """Add a row to the in-memory contacted map if the run produced an email.

    Returns True if contacted was mutated (caller is responsible for saving).
    """
    lead = final_state.get("lead") or {}
    email = lead.get("email")
    company = final_state.get("company_name", "")
    if not email or not company:
        return False

    status = final_state.get("status")
    if status not in ("drafted", "bounced"):
        return False

    rows = contacted.setdefault(company, [])
    if any(row.get("email") == email for row in rows):
        return False

    entry = {
        "name": lead.get("name", ""),
        "email": email,
        "position": lead.get("position", ""),
        "source": lead.get("source", "unknown"),
        "company_domain": final_state.get("company_domain", ""),
        "date": str(date.today()),
        "trigger": trigger,
        "touches": [],
    }
    if status == "bounced":
        entry["status"] = "bounced"
    else:
        # Persist the drafted email as the contact's first "initial" touch so
        # the Outreach page can show what was sent and seed future follow-ups.
        from backend.core.nodes import assemble_email_body

        core_body = final_state.get("email_draft", "") or ""
        entry["touches"].append({
            "id": f"t_{secrets.token_hex(4)}",
            "kind": "initial",
            "subject": final_state.get("email_subject", "") or "",
            "body": assemble_email_body(lead.get("name", ""), core_body) if core_body else "",
            "status": "draft",
            "gmail_draft_id": final_state.get("gmail_draft_id"),
            "prompt": None,
            "date": str(date.today()),
            "trigger": trigger,
        })
    rows.append(entry)
    return True
