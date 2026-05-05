"use client"

import Link from "next/link"
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react"
import {
  AlertTriangle,
  ArrowDown,
  ArrowLeft,
  Building2,
  Copy,
  ExternalLink,
  Mail,
  Play,
  RefreshCw,
  ShieldCheck,
  UserX,
  XCircle,
  Zap,
} from "lucide-react"

import { PageHeader } from "@/components/page-header"
import { PipelineDag } from "@/components/pipeline-dag"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { ApiError, events, jobs as jobsApi, type PipelineEvent } from "@/lib/api"
import type { NodeResult, ScrapedJob } from "@/lib/types"

type Reveal = Partial<
  Pick<
    ScrapedJob,
    | "company_context"
    | "company_industry"
    | "selected_internship"
    | "lead"
    | "email_verification"
    | "email_subject"
    | "email_body"
    | "gmail_draft_id"
  >
>

const NODE_RUNNING_NOTES: Record<NodeResult["name"], string> = {
  research: "Tavily · company research",
  classify: "Ollama · keyword gate",
  discover_contacts: "Hunter → Serper → Tavily",
  verify: "MyEmailVerifier",
  resume: "Matching resume evidence",
  write: "OpenRouter · drafting",
  gmail: "Creating Gmail draft",
}

function cloneJob(job: ScrapedJob): ScrapedJob {
  return {
    ...job,
    lead: job.lead ? { ...job.lead } : null,
    node_results: job.node_results ? job.node_results.map((n) => ({ ...n })) : [],
  }
}

function applyStart(job: ScrapedJob, node: NodeResult["name"], note?: string): ScrapedJob {
  const next = cloneJob(job)
  const nodes = next.node_results ?? []
  const running: NodeResult = {
    name: node,
    status: "running",
    note: note ?? NODE_RUNNING_NOTES[node],
  }
  const existingIdx = nodes.findIndex((n) => n.name === node)
  if (existingIdx >= 0) nodes[existingIdx] = running
  else nodes.push(running)
  next.node_results = nodes
  next.status = "processing"
  next.pipeline_status = "pending"
  return next
}

function applyComplete(
  job: ScrapedJob,
  node: NodeResult["name"],
  status: "success" | "skipped" | "error",
  duration_ms?: number,
  note?: string,
  reveal?: Reveal,
): ScrapedJob {
  const next = cloneJob(job)
  const nodes = next.node_results ?? []
  const completed: NodeResult = {
    name: node,
    status,
    duration_ms,
    note,
  }
  const existingIdx = nodes.findIndex((n) => n.name === node)
  if (existingIdx >= 0) nodes[existingIdx] = completed
  else nodes.push(completed)
  next.node_results = nodes
  if (reveal) Object.assign(next, reveal)
  if (node === "gmail" && status !== "error") {
    next.status = "drafted"
    next.pipeline_status = "drafted"
  }
  return next
}

function resetForFreshRun(job: ScrapedJob): ScrapedJob {
  return {
    ...cloneJob(job),
    status: "processing",
    pipeline_status: "pending",
    node_results: [],
    lead: null,
    company_context: undefined,
    company_industry: undefined,
    selected_internship: undefined,
    email_subject: "",
    email_body: undefined,
    gmail_draft_id: undefined,
    email_verification: undefined,
  }
}

// ---------------------------------------------------------------------------
// Reducer — every SSE event is dispatched here. Because React guarantees
// `dispatch` has a stable identity, we never have stale-closure problems
// in the SSE useEffect (the old code used a `workingRef` + `setWorking`
// workaround that was fragile and the root cause of stale pipeline updates).
// ---------------------------------------------------------------------------

type Action =
  | { kind: "reset"; job: ScrapedJob }
  | { kind: "event"; event: PipelineEvent }
  | { kind: "server_refresh"; job: ScrapedJob }

function jobReducer(state: ScrapedJob, action: Action): ScrapedJob {
  switch (action.kind) {
    // Parent handed us a new initial snapshot (e.g. page navigation).
    case "reset":
      return cloneJob(action.job)

    // Full server refresh — replace everything.
    case "server_refresh":
      return cloneJob(action.job)

    // An SSE event arrived — apply it to the current state.
    case "event": {
      const { event } = action
      switch (event.type) {
        case "pipeline_start":
          return resetForFreshRun(state)

        case "node_start":
          return applyStart(state, event.node, event.note)

        case "node_complete":
          return applyComplete(
            state,
            event.node,
            event.status,
            event.duration_ms,
            event.note,
            event.reveal as Reveal | undefined,
          )

        case "pipeline_complete": {
          const pipelineStatus = event.status as ScrapedJob["pipeline_status"]
          const jobStatusMap: Record<string, ScrapedJob["status"]> = {
            drafted: "drafted",
            no_lead_found: "skipped",
            bounced: "skipped",
            failed: "failed",
          }
          return {
            ...state,
            pipeline_status: pipelineStatus,
            status: jobStatusMap[pipelineStatus ?? ""] ?? state.status,
          }
        }

        default:
          return state
      }
    }

    default:
      return state
  }
}

export function LiveJobDetail({
  initialJob,
  onJobChange,
}: {
  initialJob: ScrapedJob
  onJobChange?: (job: ScrapedJob) => void
}) {
  const [job, dispatch] = useReducer(jobReducer, initialJob, cloneJob)
  const [runId, setRunId] = useState<string | null>(initialJob.run_id ?? null)
  const [isLive, setIsLive] = useState<boolean>(
    Boolean(initialJob.run_id) || initialJob.status === "processing",
  )
  const [runError, setRunError] = useState<string | null>(null)

  // Keep a ref to the parent callback so the SSE handler can call it without
  // needing to be in the effect's dependency array.
  const onJobChangeRef = useRef(onJobChange)
  onJobChangeRef.current = onJobChange

  // When the parent provides a new initialJob (e.g. navigating to a different
  // job), reset all local state to match.
  useEffect(() => {
    dispatch({ kind: "reset", job: initialJob })
    const hasRunId = Boolean(initialJob.run_id)
    const isProcessing = initialJob.status === "processing"
    setRunId(initialJob.run_id ?? null)
    setIsLive(hasRunId || isProcessing)
  }, [initialJob.id]) // Only reset when job ID changes, not on every initialJob update

  // ---- SSE subscription ---------------------------------------------------
  // `dispatch` is stable (React guarantee), so this effect only re-runs when
  // `runId` changes — exactly what we want. No stale closures possible.
  // -------------------------------------------------------------------------
  useEffect(() => {
    if (!runId) return

    let cancelled = false
    setIsLive(true)

    const close = events.subscribeRun(runId, (event) => {
      if (cancelled) return

      // Let the reducer apply the event to the current state.
      dispatch({ kind: "event", event })

      // When the pipeline finishes, fetch the final server-side state
      // (which includes persisted fields the SSE events don't carry,
      // like gmail_draft_id), but keep the subscription alive for a bit
      // to allow reconnection if the user navigates back.
      if (event.type === "pipeline_complete") {
        jobsApi
          .get(initialJob.id)
          .then((fresh) => {
            dispatch({ kind: "server_refresh", job: fresh })
            // Notify parent only after pipeline completion with the final
            // server state. We don't notify on every SSE event to avoid an
            // infinite parent→child→parent re-render loop.
            onJobChangeRef.current?.(fresh)
            // Stop showing the "live" indicator after a short delay
            setTimeout(() => {
              if (!cancelled) {
                setIsLive(false)
              }
            }, 2000)
          })
          .catch((err) => console.warn("[job detail] refresh failed", err))
      }
    })

    return () => {
      cancelled = true
      close()
    }
  }, [runId, initialJob.id])

  const handleRun = useCallback(async () => {
    setRunError(null)
    try {
      const accepted = await jobsApi.run(initialJob.id)
      setRunId(accepted.run_id)
    } catch (err) {
      setRunError(err instanceof ApiError ? err.message : "Failed to start pipeline")
    }
  }, [initialJob.id])

  const handleCancel = useCallback(() => {
    setRunId(null)
    setIsLive(false)
  }, [])

  const verificationClass =
    job.email_verification === "valid"
      ? "text-success"
      : job.email_verification === "catch_all"
        ? "text-warning"
        : "text-destructive"

  const runningNode = useMemo(
    () => (job.node_results ?? []).find((n) => n.status === "running"),
    [job.node_results],
  )

  return (
    <>
      <PageHeader
        eyebrow={
          <span className="flex items-center gap-2">
            <Link
              href="/jobs"
              className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"
            >
              <ArrowLeft className="size-3" /> Jobs
            </Link>
            <span className="text-muted-foreground">/</span>
            <span className="font-mono">{job.id}</span>
          </span>
        }
        title={job.company}
        description={job.title}
        actions={
          <>
            <Button variant="outline" size="sm" asChild>
              <a href={job.job_url} target="_blank" rel="noreferrer">
                <ExternalLink className="size-3.5" /> Open posting
              </a>
            </Button>
            {job.gmail_draft_id && !isLive ? (
              <Button asChild size="sm">
                <a
                  href={`https://mail.google.com/mail/u/0/#drafts/${job.gmail_draft_id}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  <Mail className="size-3.5" /> Open Gmail draft
                </a>
              </Button>
            ) : isLive ? (
              <Button size="sm" variant="outline" onClick={handleCancel}>
                Stop watching
              </Button>
            ) : (
              <Button size="sm" onClick={handleRun}>
                {job.status === "new" ? (
                  <>
                    <Play className="size-3.5" /> Run pipeline now
                  </>
                ) : (
                  <>
                    <RefreshCw className="size-3.5" /> Re-run pipeline
                  </>
                )}
              </Button>
            )}
          </>
        }
      />

      <div className="flex flex-col gap-6 px-6 py-6 md:px-10 md:py-8">
        {runError ? (
          <div className="rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {runError}
          </div>
        ) : null}

        {isLive ? (
          <div className="flex flex-wrap items-center gap-3 rounded-xl border border-warning/40 bg-warning/5 px-5 py-4">
            <span className="relative flex size-2.5">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-warning opacity-60" />
              <span className="relative inline-flex size-2.5 rounded-full bg-warning" />
            </span>
            <span className="text-sm font-medium tracking-tight text-warning">
              Live — pipeline running
            </span>
            <span className="font-mono text-xs text-muted-foreground">
              {runningNode
                ? `node · ${runningNode.name}${runningNode.note ? ` · ${runningNode.note}` : ""}`
                : "scheduling…"}
            </span>
            <span className="ml-auto flex items-center gap-2 text-xs text-muted-foreground">
              <Zap className="size-3.5" />
              <span className="font-mono">streaming</span>
            </span>
          </div>
        ) : null}

        <section aria-labelledby="pipeline">
          <div className="mb-3 flex items-center justify-between">
            <h2 id="pipeline" className="text-sm font-semibold tracking-tight">
              Pipeline
            </h2>
            <p className="text-xs text-muted-foreground">
              7 nodes · each step reveals data to the cards below
            </p>
          </div>
          <PipelineDag
            nodes={job.node_results}
            pipelineStatus={
              (job.pipeline_status as
                | "pending"
                | "no_lead_found"
                | "bounced"
                | "failed"
                | undefined) ?? "pending"
            }
          />

          <TerminalBanner job={job} />
        </section>

        <div className="grid gap-6 lg:grid-cols-3">
          <div className="flex flex-col gap-6 lg:col-span-1">
            <InfoCard title="Company research" icon={<Building2 className="size-4" />}>
              {job.company_context ? (
                <FadeIn key={job.company_context}>
                  <p className="text-sm leading-relaxed text-foreground/90">
                    {job.company_context}
                  </p>
                </FadeIn>
              ) : (
                <Pending label="Research" isLive={isLive && runningNode?.name === "research"} />
              )}
              {job.company_industry ? (
                <FadeIn key={`ind-${job.company_industry}`} className="mt-4">
                  <div className="flex flex-wrap gap-1.5">
                    {job.company_industry.split(",").map((tag) => (
                      <span
                        key={tag}
                        className="inline-flex items-center rounded-md border border-border bg-background/40 px-2 py-0.5 font-mono text-[10px] text-muted-foreground"
                      >
                        {tag.trim()}
                      </span>
                    ))}
                  </div>
                </FadeIn>
              ) : null}
            </InfoCard>

            <InfoCard
              title="Selected experience"
              icon={<ShieldCheck className="size-4" />}
            >
              {job.selected_internship ? (
                <FadeIn key={job.selected_internship}>
                  <p className="text-sm leading-relaxed text-foreground/90">
                    {job.selected_internship}
                  </p>
                </FadeIn>
              ) : (
                <Pending label="Resume match" isLive={isLive && runningNode?.name === "resume"} />
              )}
            </InfoCard>
          </div>

          <div className="flex flex-col gap-6 lg:col-span-2">
            <div className="rounded-xl border border-border bg-card">
              <div className="flex items-center justify-between border-b border-border px-5 py-4">
                <h3 className="text-sm font-semibold tracking-tight">Lead</h3>
                {job.lead?.source ? (
                  <span className="rounded-md border border-border bg-background/40 px-2 py-0.5 font-mono text-[10px] capitalize text-muted-foreground">
                    source · {job.lead.source}
                  </span>
                ) : null}
              </div>
              {job.lead?.email ? (
                <FadeIn key={job.lead.email}>
                  <div className="grid gap-4 p-5 md:grid-cols-2">
                    <div>
                      <p className="text-[11px] uppercase tracking-wider text-muted-foreground">
                        Name
                      </p>
                      <p className="mt-0.5 text-sm font-medium">{job.lead.name}</p>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        {job.lead.position || "—"}
                      </p>
                    </div>
                    <div>
                      <p className="text-[11px] uppercase tracking-wider text-muted-foreground">
                        Email
                      </p>
                      <p className="mt-0.5 flex items-center gap-1.5 font-mono text-sm">
                        {job.lead.email}
                        <button
                          type="button"
                          className="text-muted-foreground transition-colors hover:text-foreground"
                          aria-label="Copy email"
                          onClick={() =>
                            job.lead && navigator.clipboard?.writeText(job.lead.email)
                          }
                        >
                          <Copy className="size-3.5" />
                        </button>
                      </p>
                      {job.email_verification === "valid" ? (
                        <p className="mt-1 flex items-center gap-1 font-mono text-[11px] text-success">
                          <ShieldCheck className="size-3" />
                          Verified
                        </p>
                      ) : job.email_verification === "hunter_verified" ? (
                        <p className="mt-1 flex items-center gap-1 font-mono text-[11px] text-success">
                          <ShieldCheck className="size-3" />
                          Hunter verified
                        </p>
                      ) : job.email_verification ? (
                        <p
                          className={`mt-1 flex items-center gap-1 font-mono text-[11px] ${verificationClass}`}
                        >
                          <ShieldCheck className="size-3" />
                          <span className="uppercase">{job.email_verification}</span>
                        </p>
                      ) : job.lead?.source === "hunter" ? (
                        <p className="mt-1 flex items-center gap-1 font-mono text-[11px] text-success">
                          <ShieldCheck className="size-3" />
                          Hunter verified
                        </p>
                      ) : null}
                    </div>
                  </div>
                </FadeIn>
              ) : (
                <div className="p-5">
                  <Pending
                    label="Contact discovery"
                    isLive={
                      isLive &&
                      (runningNode?.name === "discover_contacts" ||
                        runningNode?.name === "verify")
                    }
                    emptyCopy="No contact was found. The discover_contacts node fell through Hunter → Serper → Tavily without a verifiable email."
                  />
                </div>
              )}
            </div>

            <div className="rounded-xl border border-border bg-card">
              <div className="flex items-center justify-between border-b border-border px-5 py-4">
                <h3 className="text-sm font-semibold tracking-tight">Email draft</h3>
              </div>

              {!job.email_subject &&
              !job.email_body &&
              job.pipeline_status &&
              job.pipeline_status !== "pending" &&
              job.pipeline_status !== "drafted" ? (
                <div className="p-5">
                  <p className="text-sm text-muted-foreground">
                    {job.pipeline_status === "no_lead_found"
                      ? "No draft was produced because no valid hiring contact could be located. The pipeline exited at the Discover node."
                      : job.pipeline_status === "bounced"
                        ? "No draft was produced because the discovered email failed verification. The pipeline exited at the Verify node to avoid wasting a send on an undeliverable address."
                        : "No draft was produced because an upstream node errored out. See the pipeline above for the exit point."}
                  </p>
                </div>
              ) : job.email_subject && job.email_body ? (
                <FadeIn key={job.email_subject}>
                  <div className="flex flex-col divide-y divide-border">
                    <div className="grid grid-cols-[90px_1fr] items-center gap-3 px-5 py-3">
                      <span className="text-[11px] uppercase tracking-wider text-muted-foreground">
                        Subject
                      </span>
                      <span className="text-sm font-medium">{job.email_subject}</span>
                    </div>
                    <div className="grid grid-cols-[90px_1fr] items-center gap-3 px-5 py-3">
                      <span className="text-[11px] uppercase tracking-wider text-muted-foreground">
                        To
                      </span>
                      <span className="font-mono text-xs">
                        {job.lead?.email ?? "—"}
                      </span>
                    </div>
                    <div className="px-5 py-4">
                      <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed text-foreground/90">
                        {job.email_body}
                      </pre>
                      <p className="mt-4 font-mono text-[11px] text-muted-foreground">
                        — Adish Shah · adishs.com · linkedin.com/in/adish-shah
                      </p>
                    </div>
                  </div>
                </FadeIn>
              ) : (
                <div className="p-5">
                  <Pending
                    label="Email writer"
                    isLive={
                      isLive && (runningNode?.name === "write" || runningNode?.name === "gmail")
                    }
                    emptyCopy="No draft was produced. The pipeline exited at an earlier node."
                  />
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </>
  )
}

function InfoCard({
  title,
  icon,
  children,
}: {
  title: string
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div className="rounded-xl border border-border bg-card">
      <div className="flex items-center gap-2 border-b border-border px-5 py-4 text-muted-foreground">
        {icon}
        <h3 className="text-sm font-semibold tracking-tight text-foreground">{title}</h3>
      </div>
      <div className="p-5">{children}</div>
    </div>
  )
}

function FadeIn({
  children,
  className,
}: {
  children: React.ReactNode
  className?: string
}) {
  return (
    <div
      className={`animate-in fade-in slide-in-from-bottom-1 duration-500 ${className ?? ""}`}
    >
      {children}
    </div>
  )
}

function Pending({
  label,
  isLive,
  emptyCopy,
}: {
  label: string
  isLive: boolean
  emptyCopy?: string
}) {
  if (isLive) {
    return (
      <div className="flex items-center gap-3">
        <Shimmer />
        <div className="flex-1 space-y-2">
          <div className="h-2.5 w-1/3 animate-pulse rounded bg-muted" />
          <div className="h-2 w-5/6 animate-pulse rounded bg-muted/70" />
          <div className="h-2 w-3/4 animate-pulse rounded bg-muted/50" />
        </div>
        <span className="font-mono text-[10px] uppercase tracking-wider text-warning">
          {label}…
        </span>
      </div>
    )
  }
  return (
    <p className="text-sm text-muted-foreground">
      {emptyCopy ?? `Waiting for ${label.toLowerCase()} to run.`}
    </p>
  )
}

function Shimmer() {
  return (
    <span className="relative flex size-2.5 flex-shrink-0">
      <span className="absolute inline-flex size-full animate-ping rounded-full bg-warning opacity-60" />
      <span className="relative inline-flex size-2.5 rounded-full bg-warning" />
    </span>
  )
}

function TerminalBanner({ job }: { job: ScrapedJob }) {
  const status = job.pipeline_status
  if (!status || status === "pending" || status === "drafted") return null

  const config = (() => {
    switch (status) {
      case "no_lead_found":
        return {
          tone: "neutral" as const,
          Icon: UserX,
          title: "Pipeline exited · no lead found",
          body: (
            <>
              The <span className="font-mono">discover_contacts</span> node fell
              through Hunter → Serper → Tavily without finding a verifiable
              email. The remaining nodes (verify · resume · write · gmail) were
              skipped, so no draft was created below.
            </>
          ),
        }
      case "bounced":
        return {
          tone: "destructive" as const,
          Icon: AlertTriangle,
          title: "Pipeline exited · email bounced verification",
          body: (
            <>
              A contact was discovered but{" "}
              <span className="font-mono">MyEmailVerifier</span> flagged the
              address as undeliverable. The pipeline halted at the Verify node
              to avoid wasting a send — the Gmail draft below was intentionally
              not created.
            </>
          ),
        }
      case "failed":
        return {
          tone: "destructive" as const,
          Icon: XCircle,
          title: "Pipeline failed",
          body: (
            <>
              An upstream node errored out. See the red node above for the exit
              point — the job was left in a failed state and will not be
              retried automatically. Click <span className="font-mono">Re-run pipeline</span> to try again.
            </>
          ),
        }
      default:
        return null
    }
  })()

  if (!config) return null
  const { Icon, title, body, tone } = config

  const toneClasses =
    tone === "destructive"
      ? "border-destructive/40 bg-destructive/5 text-destructive"
      : "border-warning/40 bg-warning/5 text-warning"

  return (
    <div className="relative mt-0">
      <div className="flex justify-center">
        <span
          className={cn(
            "my-1 flex size-6 items-center justify-center rounded-full border",
            tone === "destructive"
              ? "border-destructive/40 bg-destructive/5 text-destructive"
              : "border-warning/40 bg-warning/5 text-warning",
          )}
        >
          <ArrowDown className="size-3" />
        </span>
      </div>
      <div className={cn("flex gap-3 rounded-xl border px-5 py-4", toneClasses)}>
        <Icon className="mt-0.5 size-4 shrink-0" />
        <div className="flex-1">
          <p className="text-sm font-semibold tracking-tight">{title}</p>
          <p className="mt-1 text-xs leading-relaxed text-foreground/80">{body}</p>
        </div>
      </div>
      <div className="flex justify-center">
        <span
          className={cn(
            "mt-1 flex size-6 items-center justify-center rounded-full border",
            tone === "destructive"
              ? "border-destructive/40 bg-destructive/5 text-destructive"
              : "border-warning/40 bg-warning/5 text-warning",
          )}
        >
          <ArrowDown className="size-3" />
        </span>
      </div>
    </div>
  )
}
