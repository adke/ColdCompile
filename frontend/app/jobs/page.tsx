"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import Link from "next/link"
import { Search, Filter, ExternalLink, RefreshCw } from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { StatusBadge } from "@/components/status-badge"
import { TriggerBadge } from "@/components/trigger-badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { jobs as jobsApi } from "@/lib/api"
import { useGlobalEventListener } from "@/lib/events-context"
import type { JobStatus, ScrapedJob } from "@/lib/types"

const STATUS_TABS: ("all" | JobStatus)[] = [
  "all",
  "new",
  "processing",
  "drafted",
  "skipped",
  "failed",
]

export default function JobsPage() {
  return (
    <AppShell>
      <JobsBody />
    </AppShell>
  )
}

function JobsBody() {
  const [jobs, setJobs] = useState<ScrapedJob[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<(typeof STATUS_TABS)[number]>("all")
  const [query, setQuery] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const result = await jobsApi.list()
      setJobs(result)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load jobs")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useGlobalEventListener(
    (event) => {
      if (
        event.type === "job_created" ||
        event.type === "job_updated" ||
        event.type === "pipeline_complete" ||
        event.type === "cycle_complete"
      ) {
        void load()
      }
    },
    [load],
  )

  const summary = useMemo(() => {
    const base = { total: 0, new: 0, processing: 0, drafted: 0, skipped: 0, failed: 0 } as Record<string, number>
    for (const j of jobs) {
      base.total += 1
      base[j.status] = (base[j.status] ?? 0) + 1
    }
    return base
  }, [jobs])

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return jobs
      .filter((j) => {
        if (tab !== "all" && j.status !== tab) return false
        if (!q) return true
        return (
          j.company.toLowerCase().includes(q) ||
          j.title.toLowerCase().includes(q) ||
          (j.lead?.email ?? "").toLowerCase().includes(q)
        )
      })
      .sort((a, b) => (b.scraped_at ?? "").localeCompare(a.scraped_at ?? ""))
  }, [jobs, tab, query])

  return (
    <>
      <PageHeader
        eyebrow={
          <span className="flex items-center gap-2">
            <TriggerBadge trigger="scheduler" />
            <span>Scrape results</span>
          </span>
        }
        title="Jobs"
        description="Every job the scheduler has ever seen — CSV batch runs do not appear here because they never write to scraped_jobs.json. Only rows marked “new” on first sighting run the full pipeline."
        actions={
          <Button variant="outline" size="sm" onClick={load} disabled={loading}>
            <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} />
            {loading ? "Refreshing" : "Refresh"}
          </Button>
        }
      />

      <div className="flex flex-col gap-5 px-6 py-6 md:px-10 md:py-8">
        {error ? (
          <div className="rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {error}
          </div>
        ) : null}

        <div className="flex flex-wrap items-center gap-2">
          {STATUS_TABS.map((t) => {
            const count = t === "all" ? summary.total : (summary[t] ?? 0)
            const active = tab === t
            return (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={
                  "inline-flex items-center gap-2 rounded-md border px-2.5 py-1 text-xs capitalize transition-colors " +
                  (active
                    ? "border-primary/40 bg-primary/10 text-primary"
                    : "border-border bg-card text-muted-foreground hover:text-foreground")
                }
              >
                {t}
                <span className="font-mono">{count}</span>
              </button>
            )
          })}

          <div className="ml-auto flex items-center gap-2">
            <div className="relative">
              <Search className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search company, title, email…"
                className="h-8 w-64 pl-7 text-xs"
              />
            </div>
            <Button variant="outline" size="sm" disabled>
              <Filter className="size-3.5" /> Filters
            </Button>
          </div>
        </div>

        <div className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="grid grid-cols-[1.6fr_1fr_1fr_0.8fr_0.8fr_40px] gap-3 border-b border-border bg-background/40 px-5 py-2.5 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            <span>Company · Title</span>
            <span>Lead</span>
            <span className="hidden md:inline">Domain</span>
            <span>Source</span>
            <span>Status</span>
            <span className="sr-only">Open</span>
          </div>

          <ul className="divide-y divide-border">
            {filtered.map((job) => (
              <li key={job.id}>
                <Link
                  href={`/jobs/${job.id}`}
                  className="grid grid-cols-[1.6fr_1fr_1fr_0.8fr_0.8fr_40px] items-center gap-3 px-5 py-3.5 transition-colors hover:bg-accent/40"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-medium">{job.company}</p>
                    <p className="truncate text-xs text-muted-foreground">
                      {job.title}
                    </p>
                    <p className="mt-0.5 font-mono text-[10px] text-muted-foreground">
                      {job.location} · {job.date_posted}
                    </p>
                  </div>

                  <div className="min-w-0">
                    {job.lead?.email ? (
                      <>
                        <p className="truncate text-xs">{job.lead.name}</p>
                        <p className="truncate font-mono text-[11px] text-muted-foreground">
                          {job.lead.email}
                        </p>
                      </>
                    ) : (
                      <span className="font-mono text-[11px] text-muted-foreground">
                        —
                      </span>
                    )}
                  </div>

                  <div className="hidden min-w-0 md:block">
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {job.company_domain || "—"}
                    </span>
                  </div>

                  <div className="flex min-w-0 flex-col gap-1">
                    <span className="font-mono text-[11px] capitalize text-muted-foreground">
                      {job.source}
                    </span>
                    <TriggerBadge trigger="scheduler" compact />
                  </div>

                  <div>
                    <StatusBadge status={job.status} />
                  </div>

                  <div className="flex justify-end">
                    <ExternalLink className="size-3.5 text-muted-foreground" />
                  </div>
                </Link>
              </li>
            ))}

            {filtered.length === 0 && !loading ? (
              <li className="px-5 py-16 text-center text-sm text-muted-foreground">
                {jobs.length === 0
                  ? "No jobs yet. Kick off a scrape cycle from the dashboard."
                  : "No jobs match this filter."}
              </li>
            ) : null}
          </ul>
        </div>
      </div>
    </>
  )
}
