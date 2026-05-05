"use client"

import Link from "next/link"
import { useCallback, useEffect, useMemo, useState } from "react"
import {
  Briefcase,
  Send,
  CircleSlash,
  MailX,
  Play,
  Upload,
  ArrowRight,
  Gauge,
  Database,
  Clock,
  Info,
  RefreshCw,
  CheckCircle2,
  LoaderCircle,
  Search,
} from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { StatTile } from "@/components/stat-tile"
import { StatusBadge } from "@/components/status-badge"
import { TriggerBadge } from "@/components/trigger-badge"
import { Button } from "@/components/ui/button"
import {
  type DashboardSummaryResp,
  ApiError,
  dashboard,
  scraper,
} from "@/lib/api"
import { useGlobalEventListener } from "@/lib/events-context"
import { cn } from "@/lib/utils"
import type { ScrapedJob } from "@/lib/types"

const API_BUDGETS = {
  tavily: 1000,
  hunter: 500,
  serper: 2500,
  myemailverifier: 2000,
}

type CycleProgressState = {
  cycle: number | null
  phase: "starting" | "scraping" | "running" | "complete"
  completed: number
  total: number
  scraped: number
  drafted: number
  skipped: number
  failed: number
  currentCompany?: string | null
  latestCompany?: string | null
  latestStatus?: string | null
  manual?: boolean
}

export default function DashboardPage() {
  return (
    <AppShell>
      <DashboardBody />
    </AppShell>
  )
}

function DashboardBody() {
  const [data, setData] = useState<DashboardSummaryResp | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [triggering, setTriggering] = useState(false)
  const [cycleProgress, setCycleProgress] =
    useState<CycleProgressState | null>(null)

  const reload = useCallback(async () => {
    try {
      const summary = await dashboard.summary()
      setData(summary)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard")
    }
  }, [])

  useEffect(() => {
    void reload()
  }, [reload])

  // The global event listener with replay=true will automatically restore
  // cycle progress state from event history when the component mounts
  useGlobalEventListener(
    (event) => {
      if (
        event.type === "cycle_complete" ||
        event.type === "job_created" ||
        event.type === "job_updated" ||
        event.type === "csv_batch_complete" ||
        event.type === "pipeline_complete"
      ) {
        void reload()
      }

      if (event.type === "cycle_start") {
        setCycleProgress({
          cycle: event.cycle,
          phase: "scraping",
          completed: 0,
          total: 0,
          scraped: 0,
          drafted: 0,
          skipped: 0,
          failed: 0,
          manual: event.manual,
        })
      }

      if (event.type === "cycle_progress") {
        setTriggering(false)
        // Only update if the cycle is still active (not complete)
        if (event.phase !== "complete") {
          setCycleProgress({
            cycle: event.cycle,
            phase: event.phase,
            completed: event.completed,
            total: event.total,
            scraped: event.scraped,
            drafted: event.drafted,
            skipped: event.skipped,
            failed: event.failed,
            currentCompany: event.current_company,
            latestCompany: event.latest_company,
            latestStatus: event.latest_status,
            manual: event.manual,
          })
        }
      }

      if (event.type === "cycle_complete") {
        // Keep the progress visible for a bit after completion
        setCycleProgress((prev) => 
          prev ? { ...prev, phase: "complete" } : null
        )
      }
    },
    [reload],
  )

  const handleTrigger = useCallback(async () => {
    setTriggering(true)
    setCycleProgress({
      cycle: null,
      phase: "starting",
      completed: 0,
      total: 0,
      scraped: 0,
      drafted: 0,
      skipped: 0,
      failed: 0,
      manual: true,
    })
    try {
      await scraper.trigger()
    } catch (err) {
      if (err instanceof ApiError) {
        alert(err.message)
      }
      setCycleProgress(null)
      setTriggering(false)
    }
  }, [])

  useEffect(() => {
    if (cycleProgress?.phase !== "complete") return
    const timeout = window.setTimeout(() => setCycleProgress(null), 3000)
    return () => window.clearTimeout(timeout)
  }, [cycleProgress?.cycle, cycleProgress?.phase])

  if (error) {
    return <ErrorBanner message={error} onRetry={reload} />
  }
  if (!data) {
    return <LoadingBanner />
  }

  const counts = computeCounts(data)
  const recent = [...data.recentJobs]
    .sort((a, b) => (b.scraped_at ?? "").localeCompare(a.scraped_at ?? ""))
    .slice(0, 6)
  const drafts = data.recentJobs.filter((j) => j.status === "drafted").slice(0, 4)
  const recentContacts = [...data.recentContacts]
    .sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""))
    .slice(0, 5)
  const cycleActive =
    triggering || (cycleProgress !== null && cycleProgress.phase !== "complete")

  return (
    <>
      <PageHeader
        eyebrow="Overview"
        title="Dashboard"
        description={`Two independent ways to invoke the pipeline: on-demand job scraper cycles across ${data.scraperConfig.sites.length} sources and manual CSV batches.`}
        actions={
          <>
            <Button asChild variant="outline" size="sm">
              <Link href="/csv">
                <Upload className="size-3.5" /> Upload CSV
              </Link>
            </Button>
            <Button size="sm" onClick={handleTrigger} disabled={cycleActive}>
              {cycleActive ? (
                <LoaderCircle className="size-3.5 animate-spin" />
              ) : (
                <Play className="size-3.5" />
              )}
              {cycleActive
                ? cycleProgress?.total
                  ? `Running (${cycleProgress.completed}/${cycleProgress.total})`
                  : cycleProgress?.phase === "scraping"
                    ? "Scraping..."
                  : "Starting..."
                : "Run scrape cycle now"}
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-6 px-6 py-6 md:px-10 md:py-8">
        {cycleProgress ? <CycleProgressPanel progress={cycleProgress} /> : null}

        <section aria-label="Key metrics" className="flex flex-col gap-3">
          <div className="flex items-center gap-2 text-xs text-muted-foreground">
            <Info className="size-3.5" />
            <span>
              Every number below is{" "}
              <strong className="text-foreground">cumulative across all time</strong>
              {" "}— counting only jobs in scraped_jobs.json.
            </span>
          </div>
          <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
            <StatTile
              icon={<Briefcase className="size-4 text-info" />}
              label="Jobs in store"
              scope="All-time · scraper"
              scopeTooltip="Lifetime count of every job ever written to scraped_jobs.json. CSV batch runs never touch the job store."
              value={counts.jobsInStore}
              hint={`${counts.newInStore} awaiting first pipeline run · ${counts.processingInStore} currently processing`}
              accent="info"
            />
            <StatTile
              icon={<Send className="size-4 text-success" />}
              label="Drafts created"
              scope="All-time · scraper"
              scopeTooltip="Lifetime count of scraped jobs whose pipeline run successfully produced a Gmail draft."
              value={counts.totalDrafts}
              hint="Successful Gmail drafts from scraped jobs"
              accent="success"
            />
            <StatTile
              icon={<CircleSlash className="size-4 text-warning" />}
              label="Contacts skipped"
              scope="All-time · scraper"
              scopeTooltip="Lifetime count of scraper jobs the pipeline abandoned because no lead was found or the only candidate email bounced verification."
              value={counts.skipped}
              hint="No lead found or email bounced verification"
              accent="warning"
            />
            <StatTile
              icon={<MailX className="size-4 text-destructive" />}
              label="Failed"
              scope="All-time · scraper"
              scopeTooltip="Lifetime count of pipeline runs that errored out (Tavily timeout, OpenRouter failure, Gmail auth, etc.)."
              value={counts.failed}
              hint="Pipeline errors while processing scraped jobs"
              accent={counts.failed ? "destructive" : "default"}
            />
          </div>
        </section>

        <div className="grid gap-6 lg:grid-cols-3">
          <div
            className="stripe-card p-5 lg:col-span-2 stagger-reveal"
            style={{ animationDelay: "80ms" }}
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <div className="flex items-center gap-2">
                  <h2
                    className="text-sm font-semibold text-foreground"
                    style={{ letterSpacing: "-0.01em" }}
                  >
                    Jobs per scraper cycle
                  </h2>
                  <span className="rounded-md bg-info/10 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-info">
                    Scraper only
                  </span>
                </div>
                <p className="mt-1 text-xs text-muted-foreground">
                  Scraped vs. new vs. drafted across the most recent scraper cycles. CSV batch runs aren&apos;t included — see the CSV panel above.
                </p>
              </div>
              <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                <LegendDot className="bg-muted-foreground/40" /> Scraped
                <LegendDot className="bg-info" /> New
                <LegendDot className="bg-success" /> Drafted
              </div>
            </div>
            <CycleTimeline timeline={data.cycleTimeline} />
          </div>

          <div
            className="stripe-card p-5 stagger-reveal"
            style={{ animationDelay: "100ms" }}
          >
            <div className="flex items-center justify-between">
              <h2
                className="text-sm font-semibold text-foreground"
                style={{ letterSpacing: "-0.01em" }}
              >
                API usage
              </h2>
              <Gauge className="size-4 text-muted-foreground magnetic-icon" />
            </div>
            <div className="mt-1 flex items-center gap-1.5">
              <span className="rounded-md bg-warning/10 px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-warning">
                Current run
              </span>
              <span className="text-[11px] text-muted-foreground">
                counted since process start
              </span>
            </div>
            <ul className="mt-4 flex flex-col gap-3">
              <ApiRow
                label="Tavily"
                used={data.runStats.tavily_api_calls}
                budget={API_BUDGETS.tavily}
              />
              <ApiRow
                label="Hunter"
                used={data.runStats.hunter_api_calls}
                budget={API_BUDGETS.hunter}
              />
              <ApiRow
                label="Serper"
                used={data.runStats.serper_api_calls}
                budget={API_BUDGETS.serper}
              />
              <ApiRow
                label="MyEmailVerifier"
                used={data.runStats.myemailverifier_api_calls}
                budget={API_BUDGETS.myemailverifier}
              />
            </ul>
            <div className="mt-5 flex items-center justify-between gap-4 rounded-md bg-muted px-3 py-2 text-xs">
              <span className="flex shrink-0 items-center gap-1.5 text-muted-foreground">
                <Database className="size-3.5" /> Cache
              </span>
              <span className="flex shrink-0 items-center gap-1 font-mono whitespace-nowrap">
                <span className="text-success">{data.runStats.cache_hits}</span>
                <span className="text-muted-foreground">hits ·</span>
                <span className="text-foreground">{data.runStats.cache_misses}</span>
                <span className="text-muted-foreground">misses</span>
              </span>
            </div>
          </div>
        </div>

        <div className="grid gap-6 lg:grid-cols-3">
          <div
            className="stripe-card lg:col-span-2 stagger-reveal"
            style={{ animationDelay: "120ms" }}
          >
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <div>
                <h2
                  className="text-sm font-semibold text-foreground"
                  style={{ letterSpacing: "-0.01em" }}
                >
                  Recent scraper jobs
                </h2>
                <p className="text-xs text-muted-foreground">
                  Scraped by the on-demand scraper. CSV batch contacts show up on the right.
                </p>
              </div>
              <Button asChild variant="ghost" size="sm">
                <Link href="/jobs">
                  View all <ArrowRight className="size-3.5" />
                </Link>
              </Button>
            </div>
            <ul className="divide-y divide-border">
              {recent.length === 0 ? (
                <li className="px-5 py-10 text-center text-sm text-muted-foreground">
                  No jobs yet. Trigger a scrape cycle to populate the store.
                </li>
              ) : (
                recent.map((job) => <RecentRow key={job.id} job={job} />)
              )}
            </ul>
          </div>

          <div className="stripe-card stagger-reveal" style={{ animationDelay: "140ms" }}>
            <div className="flex items-center justify-between border-b border-border px-5 py-4">
              <div>
                <h2
                  className="text-sm font-semibold text-foreground"
                  style={{ letterSpacing: "-0.01em" }}
                >
                  Recent outreach
                </h2>
                <p className="text-xs text-muted-foreground">
                  Latest contacted emails across both triggers
                </p>
              </div>
              <Clock className="size-4 text-muted-foreground magnetic-icon" />
            </div>
            <ul className="divide-y divide-border">
              {recentContacts.length === 0 ? (
                <li className="px-5 py-10 text-center text-sm text-muted-foreground">
                  No contacts yet.
                </li>
              ) : (
                recentContacts.map((c) => (
                  <li key={`${c.company}-${c.email}`} className="px-5 py-3.5">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-medium">{c.company}</p>
                        <p className="truncate text-xs text-muted-foreground">
                          {c.name || "—"}
                        </p>
                        <p className="truncate font-mono text-[11px] text-muted-foreground">
                          {c.email}
                        </p>
                      </div>
                      {c.trigger ? <TriggerBadge trigger={c.trigger} compact /> : null}
                    </div>
                    <p className="mt-1 font-mono text-[10px] text-muted-foreground">
                      {c.date} · via {c.source}
                    </p>
                  </li>
                ))
              )}
            </ul>
          </div>
        </div>

        <div className="stripe-card stagger-reveal" style={{ animationDelay: "160ms" }}>
          <div className="flex items-center justify-between border-b border-border px-5 py-4">
            <div>
              <h2
                className="text-sm font-semibold text-foreground"
                style={{ letterSpacing: "-0.01em" }}
              >
                Latest drafts ready in Gmail
              </h2>
              <p className="text-xs text-muted-foreground">
                Click any to open the full research + email preview.
              </p>
            </div>
          </div>
          <ul className="grid gap-0 md:grid-cols-2 lg:grid-cols-4">
            {drafts.length === 0 ? (
              <li className="col-span-full px-5 py-8 text-center text-sm text-muted-foreground">
                No drafts yet.
              </li>
            ) : (
              drafts.map((job) => (
                <li
                  key={job.id}
                  className="border-b border-border p-5 md:border-r last:md:border-r-0"
                >
                  <Link
                    href={`/jobs/${job.id}`}
                    className="group flex flex-col gap-1"
                  >
                    <div className="flex items-center justify-between">
                      <span className="truncate text-sm font-medium">{job.company}</span>
                      <StatusBadge status={job.status} />
                    </div>
                    <p className="line-clamp-2 text-xs text-muted-foreground">
                      {job.email_subject}
                    </p>
                    <p className="truncate font-mono text-[11px] text-muted-foreground">
                      {job.lead?.email} · {job.lead?.source}
                    </p>
                  </Link>
                </li>
              ))
            )}
          </ul>
        </div>
      </div>
    </>
  )
}

function computeCounts(data: DashboardSummaryResp) {
  return {
    jobsInStore: data.jobSummary.total,
    newInStore: data.jobSummary.new,
    processingInStore: data.jobSummary.processing,
    totalDrafts: data.jobSummary.drafted,
    skipped: data.jobSummary.skipped,
    failed: data.jobSummary.failed,
  }
}

function CycleProgressPanel({ progress }: { progress: CycleProgressState }) {
  const hasTotal = progress.total > 0
  const percent = hasTotal
    ? Math.min(100, Math.round((progress.completed / progress.total) * 100))
    : progress.phase === "complete"
      ? 100
      : 0
  const isIndeterminate =
    progress.phase === "starting" || progress.phase === "scraping"
  const isComplete = progress.phase === "complete"
  const title = isComplete
    ? "Scrape cycle complete"
    : progress.phase === "running"
      ? "Scrape cycle running"
      : "Preparing scrape cycle"
  const detail = progress.currentCompany
    ? `Running pipeline for ${progress.currentCompany}`
    : progress.latestCompany
      ? `Last finished: ${progress.latestCompany} · ${formatPipelineStatus(progress.latestStatus)}`
      : progress.phase === "scraping"
        ? "Collecting fresh job matches before the pipeline queue starts."
        : progress.phase === "starting"
          ? "Opening the cycle and waiting for the scraper to report back."
          : hasTotal
            ? "All queued jobs have finished the pipeline."
            : "No new jobs were queued for this cycle."

  return (
    <section
      aria-label="Scrape cycle progress"
      aria-live="polite"
      className={cn(
        "stripe-card overflow-hidden p-5 stagger-reveal",
        isComplete ? "border border-success/20" : "border border-primary/20",
      )}
    >
      <div className="flex flex-col gap-4">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-start">
          <div className="flex min-w-0 items-start gap-3">
            <div
              className={cn(
                "flex size-10 shrink-0 items-center justify-center rounded-lg",
                isComplete
                  ? "bg-success/10 text-success"
                  : "bg-primary/10 text-primary",
              )}
            >
              {isComplete ? (
                <CheckCircle2 className="size-5" />
              ) : progress.phase === "scraping" ? (
                <Search className="size-5" />
              ) : (
                <LoaderCircle className="size-5 animate-spin" />
              )}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-foreground">{title}</h2>
                {progress.cycle ? (
                  <span className="rounded-md border border-border bg-background/50 px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
                    #{progress.cycle}
                  </span>
                ) : null}
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{detail}</p>
            </div>
          </div>
          <div className="flex shrink-0 items-baseline gap-2 font-mono">
            <span className="text-2xl font-semibold text-foreground">
              {isIndeterminate && !hasTotal ? "--" : `${percent}%`}
            </span>
            <span className="text-xs text-muted-foreground">
              {hasTotal ? `${progress.completed}/${progress.total}` : "discovering"}
            </span>
          </div>
        </div>

        <div
          className="relative h-2 overflow-hidden rounded-full bg-muted"
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={hasTotal ? progress.total : 100}
          aria-valuenow={hasTotal ? progress.completed : undefined}
        >
          {isIndeterminate && !hasTotal ? (
            <div className="absolute inset-y-0 left-0 w-1/3 rounded-full bg-gradient-to-r from-primary via-info to-success animate-progress-indeterminate" />
          ) : (
            <div
              className={cn(
                "h-full rounded-full transition-all duration-700",
                isComplete
                  ? "bg-success"
                  : "bg-gradient-to-r from-primary via-info to-success",
              )}
              style={{
                width: `${percent}%`,
                transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
              }}
            />
          )}
        </div>

        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <ProgressStat label="Scraped" value={progress.scraped} />
          <ProgressStat label="Queued" value={progress.total} />
          <ProgressStat
            label="Drafted"
            value={progress.drafted}
            className="text-success"
          />
          <ProgressStat
            label="Skipped"
            value={progress.skipped}
            className="text-warning"
          />
          <ProgressStat
            label="Failed"
            value={progress.failed}
            className={progress.failed ? "text-destructive" : undefined}
          />
        </div>
      </div>
    </section>
  )
}

function ProgressStat({
  label,
  value,
  className,
}: {
  label: string
  value: number
  className?: string
}) {
  return (
    <div className="rounded-lg border border-border bg-background/50 px-3 py-2">
      <p className="text-[10px] font-semibold uppercase text-muted-foreground">
        {label}
      </p>
      <p className={cn("mt-0.5 font-mono text-sm text-foreground", className)}>
        {value}
      </p>
    </div>
  )
}

function formatPipelineStatus(status?: string | null) {
  return (
    {
      drafted: "Drafted",
      no_lead_found: "No lead",
      bounced: "Bounced",
      failed: "Failed",
    }[status ?? ""] ?? "Finished"
  )
}

function LegendDot({ className }: { className: string }) {
  return <span className={`inline-block size-2 rounded-full ${className}`} aria-hidden />
}

function ApiRow({
  label,
  used,
  budget,
}: {
  label: string
  used: number
  budget: number
}) {
  const pct = Math.min(100, Math.round((used / budget) * 100))
  const barColor =
    pct > 80 ? "bg-destructive" : pct > 50 ? "bg-warning" : "bg-primary"
  return (
    <li>
      <div className="mb-1 flex items-center justify-between text-xs">
        <span className="text-muted-foreground">{label}</span>
        <span className="font-mono">
          <span className="text-foreground">{used}</span>
          <span className="text-muted-foreground"> / {budget}</span>
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted">
        <div
          className={`h-full rounded-full transition-all ${barColor}`}
          style={{
            width: `${pct}%`,
            transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)",
          }}
          aria-hidden
        />
      </div>
    </li>
  )
}

function RecentRow({ job }: { job: ScrapedJob }) {
  return (
    <li>
      <Link
        href={`/jobs/${job.id}`}
        className="flex items-center gap-4 px-5 py-3.5 transition-colors hover:bg-accent/40"
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-medium text-foreground">
              {job.company}
            </span>
            <span className="hidden text-muted-foreground md:inline">·</span>
            <span className="hidden truncate text-sm text-muted-foreground md:inline">
              {job.title}
            </span>
          </div>
          <p className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
            {job.source} · {job.location} · {job.date_posted}
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-3">
          <TriggerBadge trigger="scraper" compact />
          <StatusBadge status={job.status} />
        </div>
      </Link>
    </li>
  )
}

function CycleTimeline({
  timeline,
}: {
  timeline: DashboardSummaryResp["cycleTimeline"]
}) {
  const data = useMemo(() => {
    if (timeline.length === 0) return []
    return timeline.map((row) => ({
      label: row.timestamp ? shortTimestamp(row.timestamp) : `#${row.cycle}`,
      scraped: row.scraped,
      new_: row.new,
      drafted: row.drafted,
    }))
  }, [timeline])

  if (data.length === 0) {
    return (
      <div className="mt-10 flex items-center justify-center rounded-md border border-dashed border-border py-16 text-center text-sm text-muted-foreground">
        No cycles recorded yet. Press Run scrape cycle now to kick off the first one.
      </div>
    )
  }

  const maxScraped = Math.max(...data.map((d) => d.scraped), 1)

  return (
    <div className="mt-5">
      <div className="flex h-40 items-end gap-1.5">
        {data.map((d, i) => (
          <div
            key={`${d.label}-${i}`}
            className="group relative flex h-full flex-1 flex-col items-center justify-end"
          >
            <div
              className="w-full rounded-t-sm bg-border"
              style={{ height: `${(d.scraped / maxScraped) * 100}%` }}
              aria-hidden
            />
            <div
              className="absolute bottom-0 w-full rounded-t-sm bg-info/70"
              style={{ height: `${(d.new_ / maxScraped) * 100}%` }}
              aria-hidden
            />
            <div
              className="absolute bottom-0 w-full rounded-t-sm bg-primary"
              style={{ height: `${(d.drafted / maxScraped) * 100}%` }}
              aria-hidden
            />
            <div className="pointer-events-none absolute -top-16 z-10 hidden min-w-[140px] flex-col gap-0.5 rounded-md border border-border bg-popover p-2 text-[11px] text-popover-foreground shadow-lg group-hover:flex">
              <span className="font-mono text-muted-foreground">{d.label}</span>
              <span>
                <span className="text-muted-foreground">scraped</span>{" "}
                <span className="font-mono">{d.scraped}</span>
              </span>
              <span>
                <span className="text-muted-foreground">new</span>{" "}
                <span className="font-mono text-info">{d.new_}</span>
              </span>
              <span>
                <span className="text-muted-foreground">drafted</span>{" "}
                <span className="font-mono text-primary">{d.drafted}</span>
              </span>
            </div>
          </div>
        ))}
      </div>
      <div className="mt-2 flex justify-between font-mono text-[10px] text-muted-foreground">
        <span>{data[0].label}</span>
        <span>{data[data.length - 1].label}</span>
      </div>
    </div>
  )
}

function LoadingBanner() {
  return (
    <div className="flex h-[60vh] w-full items-center justify-center">
      <p className="text-sm text-muted-foreground">Loading dashboard…</p>
    </div>
  )
}

function ErrorBanner({
  message,
  onRetry,
}: {
  message: string
  onRetry: () => void
}) {
  return (
    <div className="flex h-[60vh] w-full flex-col items-center justify-center gap-3 px-6 text-center">
      <p className="text-sm text-destructive">{message}</p>
      <Button variant="outline" size="sm" onClick={onRetry}>
        <RefreshCw className="size-3.5" /> Retry
      </Button>
    </div>
  )
}

function shortTimestamp(iso: string): string {
  try {
    const date = new Date(iso)
    return date.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    })
  } catch {
    return iso
  }
}
