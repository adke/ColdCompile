"""Pydantic response/request models shared by all routers.

Shapes mirror `frontend/lib/types.ts` so the UI has zero schema drift.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from typing_extensions import Annotated


def _none_to_empty(value: Any) -> Any:
    """Coerce None to empty string. Scraped data sometimes has null fields
    (e.g. Hunter returns null `position` for role inboxes) and we don't want
    to reject those payloads with a 500 at serialization time."""
    return "" if value is None else value


NullableStr = Annotated[str, BeforeValidator(_none_to_empty)]


JobStatus = Literal["new", "processing", "drafted", "skipped", "failed"]
PipelineStatus = Literal["pending", "drafted", "no_lead_found", "bounced", "failed"]
NodeName = Literal[
    "research", "classify", "discover_contacts", "verify", "resume", "write", "gmail"
]
NodeStatus = Literal["idle", "running", "success", "skipped", "error"]


class Lead(BaseModel):
    name: NullableStr = ""
    email: NullableStr = ""
    position: NullableStr = ""
    source: NullableStr = "unknown"


class NodeResult(BaseModel):
    name: NodeName
    status: NodeStatus
    duration_ms: Optional[int] = None
    note: Optional[str] = None


class ScrapedJob(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    title: str
    company: str
    location: str = ""
    job_url: str = ""
    description: str = ""
    source: str = ""
    date_posted: str = ""
    company_domain: str = ""
    scraped_at: str = ""
    status: JobStatus = "new"
    lead: Optional[Lead] = None
    email_subject: str = ""

    company_context: Optional[str] = None
    company_industry: Optional[str] = None
    selected_internship: Optional[str] = None
    email_body: Optional[str] = None
    gmail_draft_id: Optional[str] = None
    email_verification: Optional[str] = None
    pipeline_status: Optional[PipelineStatus] = None
    node_results: Optional[list[NodeResult]] = None

    run_id: Optional[str] = None


class RunStatsModel(BaseModel):
    tavily_api_calls: int = 0
    hunter_api_calls: int = 0
    serper_api_calls: int = 0
    myemailverifier_api_calls: int = 0
    cache_hits: int = 0
    cache_misses: int = 0


class ScraperConfigModel(BaseModel):
    search_queries: list[str]
    location: str
    sites: list[str]
    interval_minutes: int
    results_per_query: int
    hours_old: int
    target_role: str
    max_jobs_per_cycle: int = 10
    positive_keywords: list[str] = Field(default_factory=list)
    negative_keywords: list[str] = Field(default_factory=list)


class CsvTarget(BaseModel):
    company_name: str
    target_role: str
    domain: str


class JobSummary(BaseModel):
    total: int = 0
    new: int = 0
    processing: int = 0
    drafted: int = 0
    skipped: int = 0
    failed: int = 0


class CycleStats(BaseModel):
    cycle: int
    scraped: int = 0
    new_: int = Field(default=0, alias="new")
    drafted: int = 0
    timestamp: Optional[str] = None

    model_config = ConfigDict(populate_by_name=True)


class SchedulerState(BaseModel):
    running: bool
    secondsUntilNextRun: Optional[int] = None
    lastCycleAt: Optional[str] = None
    lastCycle: Optional[dict] = None
    currentCycle: Optional[int] = None


class LastCsvRun(BaseModel):
    batch_id: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    total_rows: int = 0
    drafted: int = 0
    skipped: int = 0
    failed: int = 0


class DashboardSummary(BaseModel):
    runStats: RunStatsModel
    jobSummary: JobSummary
    schedulerState: SchedulerState
    scraperConfig: ScraperConfigModel
    lastCsvRun: Optional[LastCsvRun] = None
    cycleTimeline: list[CycleStats]
    recentJobs: list[ScrapedJob]
    recentContacts: list[dict]


class RedactedKey(BaseModel):
    present: bool
    last4: str = ""


class SettingsResponse(BaseModel):
    api_keys: dict[str, RedactedKey]
    models: dict[str, str]
    resume: dict[str, Any]
    gmail: dict[str, Any]
    runtime: dict[str, Any]


class UpdateKeysRequest(BaseModel):
    tavily: Optional[str] = None
    hunter: Optional[str] = None
    serper: Optional[str] = None
    openrouter: Optional[str] = None
    myemailverifier: Optional[str] = None


class UpdateModelsRequest(BaseModel):
    ollama: Optional[str] = None
    openrouter_email: Optional[str] = None


class RunAccepted(BaseModel):
    run_id: str
    job_id: str


class CsvRunAccepted(BaseModel):
    batch_id: str
    rows: int
