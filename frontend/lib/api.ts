/**
 * Typed API client for the FastAPI backend.
 *
 * All requests are same-origin `/api/*` thanks to the rewrite in
 * next.config.mjs (see NEXT_PUBLIC_API_BASE for override). Server-Sent Events
 * go through the same proxy, so EventSource works without CORS.
 */

import type {
  ContactedEntry,
  ContactedHistory,
  CsvTarget,
  NodeResult,
  OutreachContact,
  OutreachTouchKind,
  RunStats,
  ScrapedJob,
  ScraperConfig,
} from "./types"

const BASE = process.env.NEXT_PUBLIC_API_BASE ?? ""

// EventSource (SSE) must bypass the Next.js rewrite proxy, which buffers
// streaming responses and delivers events in batches instead of real-time.
// Connect directly to the backend for SSE connections.
const SSE_BASE =
  process.env.NEXT_PUBLIC_SSE_BASE ??
  process.env.NEXT_PUBLIC_API_BASE ??
  "http://localhost:8000"

// Long-running requests (LLM compose can take ~40s due to local model calls)
// must bypass the Next.js rewrite proxy: it aborts the upstream connection
// after ~30s and returns a bare "500 Internal Server Error", even though the
// backend completes successfully. Hit the backend directly instead — CORS is
// configured server-side for the dev origins.
const DIRECT_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000"

export class ApiError extends Error {
  status: number
  body: unknown
  constructor(status: number, message: string, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

async function request<T>(
  path: string,
  init?: RequestInit & { json?: unknown; direct?: boolean },
): Promise<T> {
  const { json, direct, ...rest } = init ?? {}
  const headers = new Headers(rest.headers)
  let body = rest.body
  if (json !== undefined) {
    headers.set("Content-Type", "application/json")
    body = JSON.stringify(json)
  }
  const base = direct ? DIRECT_BASE : BASE
  const res = await fetch(`${base}${path}`, { ...rest, headers, body })
  if (!res.ok) {
    let payload: unknown = null
    try {
      payload = await res.json()
    } catch {
      try {
        payload = await res.text()
      } catch {
        payload = null
      }
    }
    const msg =
      payload &&
      typeof payload === "object" &&
      "detail" in payload &&
      typeof (payload as { detail: unknown }).detail === "string"
        ? (payload as { detail: string }).detail
        : `Request failed: ${res.status} ${res.statusText}`
    throw new ApiError(res.status, msg, payload)
  }
  if (res.status === 204) return undefined as T
  const text = await res.text()
  return (text ? JSON.parse(text) : undefined) as T
}

// ---------- Dashboard -------------------------------------------------------

export interface JobSummaryResp {
  total: number
  new: number
  processing: number
  drafted: number
  skipped: number
  failed: number
}

export interface CycleRunResp {
  cycle?: number
  scraped?: number
  new?: number
  drafted?: number
  no_lead?: number
  bounced?: number
  failed?: number
  timestamp?: string
}

export interface CycleStateResp {
  lastCycleAt: string | null
  lastCycle: CycleRunResp | null
  currentCycle?: number
}

export interface LastCsvRunResp {
  batch_id: string | null
  started_at: string | null
  finished_at: string | null
  total_rows: number
  drafted: number
  skipped: number
  failed: number
}

export interface CycleStatsResp {
  cycle: number
  scraped: number
  new: number
  drafted: number
  timestamp?: string | null
}

export interface DashboardSummaryResp {
  runStats: RunStats
  jobSummary: JobSummaryResp
  lastCycle: CycleRunResp | null
  currentCycle?: number | null
  scraperConfig: ScraperConfig
  lastCsvRun: LastCsvRunResp | null
  cycleTimeline: CycleStatsResp[]
  recentJobs: ScrapedJob[]
  recentContacts: (ContactedEntry & { company: string })[]
}

export const dashboard = {
  summary: () => request<DashboardSummaryResp>("/api/dashboard/summary"),
}

// ---------- Jobs ------------------------------------------------------------

export const jobs = {
  list: (params?: { status?: string; q?: string; limit?: number }) => {
    const qs = new URLSearchParams()
    if (params?.status) qs.set("status", params.status)
    if (params?.q) qs.set("q", params.q)
    if (params?.limit) qs.set("limit", String(params.limit))
    const suffix = qs.toString() ? `?${qs.toString()}` : ""
    return request<ScrapedJob[]>(`/api/jobs${suffix}`)
  },
  get: (id: string) => request<ScrapedJob>(`/api/jobs/${encodeURIComponent(id)}`),
  run: (id: string) =>
    request<{ run_id: string; job_id: string }>(
      `/api/jobs/${encodeURIComponent(id)}/run`,
      { method: "POST" },
    ),
}

// ---------- Contacts --------------------------------------------------------

export const contacts = {
  list: () => request<ContactedHistory>("/api/contacts"),
  flat: () =>
    request<(ContactedEntry & { company: string })[]>("/api/contacts/flat"),
  exportUrl: () => `${BASE}/api/contacts/export`,
}

// ---------- Outreach --------------------------------------------------------

export interface ComposeResp {
  subject: string
  body: string
  domain?: string
}

export interface AddContactInput {
  company: string
  name: string
  email: string
  position?: string
  domain?: string
}

export interface ComposeInput {
  company: string
  name?: string
  email?: string
  position?: string
  domain?: string
  mode: OutreachTouchKind
  prompt?: string
}

export interface DraftInput {
  company: string
  name?: string
  email: string
  position?: string
  domain?: string
  subject: string
  body: string
  mode: OutreachTouchKind
  prompt?: string | null
}

export const outreach = {
  list: () => request<OutreachContact[]>("/api/outreach/contacts"),
  addContact: (body: AddContactInput) =>
    request<OutreachContact>("/api/outreach/contacts", {
      method: "POST",
      json: body,
    }),
  compose: (body: ComposeInput) =>
    // `direct: true` bypasses the Next.js rewrite proxy (~30s timeout) since
    // composing can take ~40s; the request goes straight to the backend.
    request<ComposeResp>("/api/outreach/compose", {
      method: "POST",
      json: body,
      direct: true,
    }),
  draft: (body: DraftInput) =>
    request<{ contact: OutreachContact; gmail_draft_id: string }>(
      "/api/outreach/draft",
      { method: "POST", json: body },
    ),
}

// ---------- CSV batch -------------------------------------------------------

export const csv = {
  runFile: (file: File) => {
    const fd = new FormData()
    fd.append("file", file)
    return request<{ batch_id: string; rows: number }>("/api/csv/run", {
      method: "POST",
      body: fd,
    })
  },
  runRows: (rows: CsvTarget[]) =>
    request<{ batch_id: string; rows: number }>("/api/csv/run", {
      method: "POST",
      json: { rows },
    }),
  state: () => request<LastCsvRunResp | null>("/api/csv/state"),
}

// ---------- Scraper ---------------------------------------------------------

export const scraper = {
  config: () => request<ScraperConfig>("/api/scraper/config"),
  saveConfig: (config: ScraperConfig) =>
    request<ScraperConfig>("/api/scraper/config", {
      method: "PUT",
      json: config,
    }),
  trigger: () =>
    request<CycleStateResp>("/api/scraper/trigger", { method: "POST" }),
}

// ---------- Settings --------------------------------------------------------

export interface RedactedKey {
  present: boolean
  last4: string
}

export interface SettingsResp {
  api_keys: Record<string, RedactedKey>
  models: { ollama?: string; openrouter_email?: string } & Record<string, string>
  resume: { filename?: string; exists: boolean; size_bytes: number }
  gmail: { credentials_uploaded: boolean; connected: boolean }
  runtime: Record<string, unknown>
}

export const settings = {
  get: () => request<SettingsResp>("/api/settings"),
  saveKeys: (keys: Partial<Record<string, string>>) =>
    request<SettingsResp>("/api/settings/keys", { method: "PUT", json: keys }),
  saveModels: (models: Partial<Record<string, string>>) =>
    request<SettingsResp>("/api/settings/models", { method: "PUT", json: models }),
  uploadResume: (file: File) => {
    const fd = new FormData()
    fd.append("file", file)
    return request<SettingsResp>("/api/settings/resume", {
      method: "POST",
      body: fd,
    })
  },
  gmailStatus: () =>
    request<{ credentials_uploaded: boolean; connected: boolean }>(
      "/api/settings/gmail",
    ),
  uploadGmailCredentials: (file: File) => {
    const fd = new FormData()
    fd.append("file", file)
    return request<SettingsResp>("/api/settings/gmail/credentials", {
      method: "POST",
      body: fd,
    })
  },
  disconnectGmail: () =>
    request<SettingsResp>("/api/settings/gmail", { method: "DELETE" }),
}

// ---------- Server-Sent Events ---------------------------------------------

export type PipelineEvent =
  | {
      type: "pipeline_start"
      run_id: string
      job_id?: string | null
      trigger: string
      company?: string
      started_at: string
      status?: string
    }
  | {
      type: "node_start"
      node: NodeResult["name"]
      note?: string
    }
  | {
      type: "node_complete"
      node: NodeResult["name"]
      status: "success" | "skipped" | "error"
      duration_ms?: number
      note?: string
      reveal?: Record<string, unknown>
    }
  | {
      type: "pipeline_complete"
      run_id: string
      job_id?: string | null
      status: string
      final_status?: string
      finished_at: string
    }

export type GlobalEvent =
  | PipelineEvent
  | { type: "cycle_start"; cycle: number; started_at: string; manual: boolean }
  | {
      type: "cycle_progress"
      cycle: number
      manual: boolean
      phase: "scraping" | "running" | "complete"
      completed: number
      total: number
      scraped: number
      new: number
      drafted: number
      no_lead: number
      bounced: number
      skipped: number
      failed: number
      current_job_id?: string | null
      current_company?: string | null
      latest_job_id?: string | null
      latest_company?: string | null
      latest_status?: string | null
    }
  | {
      type: "cycle_complete"
      cycle: number
      stats: CycleRunResp
      manual: boolean
    }
  | { type: "job_created"; job: ScrapedJob }
  | {
      type: "job_updated"
      id: string
      status: string
      run_id?: string | null
    }
  | {
      type: "csv_batch_start"
      batch_id: string
      rows: number
      started_at: string
    }
  | {
      type: "csv_row_complete"
      batch_id: string
      row_index: number
      company: string
      status: string
    }
  | {
      type: "csv_batch_complete"
      batch_id: string
      stats: { drafted: number; skipped: number; failed: number }
      finished_at: string
    }

function subscribe<T>(path: string, onEvent: (event: T) => void): () => void {
  const source = new EventSource(`${SSE_BASE}${path}`)
  source.onmessage = (msg) => {
    if (!msg.data) return
    try {
      onEvent(JSON.parse(msg.data) as T)
    } catch (err) {
      console.warn("[api] failed to parse SSE payload", err, msg.data)
    }
  }
  source.onerror = (err) => {
    console.debug("[api] SSE error", err)
  }
  return () => source.close()
}

export const events = {
  subscribeGlobal: (onEvent: (event: GlobalEvent) => void) =>
    subscribe<GlobalEvent>("/api/events", onEvent),
  subscribeRun: (runId: string, onEvent: (event: PipelineEvent) => void) =>
    subscribe<PipelineEvent>(
      `/api/events/runs/${encodeURIComponent(runId)}`,
      onEvent,
    ),
}
