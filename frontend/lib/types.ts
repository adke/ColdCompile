// Mirrors the Pydantic schemas in backend/app/schemas.py and the
// LangGraph OutreachState. Keep these in sync when either side changes.

export type JobStatus =
  | "new"
  | "processing"
  | "drafted"
  | "skipped"
  | "failed"

export type PipelineStatus =
  | "pending"
  | "drafted"
  | "no_lead_found"
  | "bounced"
  | "failed"

export type LeadSource = "hunter" | "serper" | "tavily" | "unknown"

export interface Lead {
  name: string
  email: string
  position: string
  source: LeadSource
}

export interface ScrapedJob {
  id: string
  title: string
  company: string
  location: string
  job_url: string
  description: string
  source: string // linkedin, indeed, glassdoor, zip_recruiter, google
  date_posted: string
  company_domain: string
  scraped_at: string
  status: JobStatus
  lead: Lead | null
  email_subject: string
  // Populated when the pipeline has fully run:
  company_context?: string
  company_industry?: string
  selected_internship?: string
  email_body?: string
  gmail_draft_id?: string
  email_verification?:
    | "valid"
    | "catch_all"
    | "invalid"
    | "unknown"
    | "hunter_verified"
  pipeline_status?: PipelineStatus
  node_results?: NodeResult[]
  // Set by the backend when a pipeline run is currently active for this job.
  run_id?: string | null
}

export interface NodeResult {
  name:
    | "research"
    | "classify"
    | "discover_contacts"
    | "verify"
    | "resume"
    | "write"
    | "gmail"
  status: "idle" | "running" | "success" | "skipped" | "error"
  duration_ms?: number
  note?: string
}

export type TriggerSource = "scraper" | "csv"

export interface ContactedEntry {
  name: string
  email: string
  position: string
  source: LeadSource
  date: string
  status?: "bounced" | "sent" | "drafted"
  // Scraper cycle vs manual CSV batch. Set by the backend when the
  // pipeline writes the row to contacted.json.
  trigger?: TriggerSource
}

export type ContactedHistory = Record<string, ContactedEntry[]>

export type OutreachTouchKind = "initial" | "follow_up"

export interface OutreachTouch {
  id: string
  kind: OutreachTouchKind
  subject: string
  body: string
  status: string
  gmail_draft_id?: string | null
  prompt?: string | null
  date: string
  trigger?: string
}

export interface OutreachContact {
  company: string
  name: string
  email: string
  position: string
  source: string
  domain: string
  touches: OutreachTouch[]
  touch_count: number
  last_contacted: string
  last_status: string
}

export interface RunStats {
  tavily_api_calls: number
  hunter_api_calls: number
  serper_api_calls: number
  myemailverifier_api_calls: number
  cache_hits: number
  cache_misses: number
}

export interface ScraperConfig {
  search_queries: string[]
  location: string
  sites: string[]
  interval_minutes: number
  results_per_query: number
  hours_old: number
  target_role: string
  positive_keywords: string[]
  negative_keywords: string[]
}

export interface CsvTarget {
  company_name: string
  target_role: string
  domain: string
}
