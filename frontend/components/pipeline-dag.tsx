import { Fragment } from "react"
import { cn } from "@/lib/utils"
import type { NodeResult } from "@/lib/types"
import {
  Search,
  Tags,
  UserSearch,
  ShieldCheck,
  FileText,
  PenLine,
  Mail,
  Check,
  X,
  Loader2,
  Minus,
  Ban,
} from "lucide-react"

export type PipelineStatus =
  | "pending"
  | "no_lead_found"
  | "bounced"
  | "failed"

type VisualStatus =
  | "idle"
  | "running"
  | "success"
  | "error"
  | "skipped_ok"
  | "skipped"
  | "halted"

const NODES: { name: NodeResult["name"]; label: string; icon: typeof Search }[] = [
  { name: "research", label: "Research", icon: Search },
  { name: "classify", label: "Classify", icon: Tags },
  { name: "discover_contacts", label: "Discover", icon: UserSearch },
  { name: "verify", label: "Verify", icon: ShieldCheck },
  { name: "resume", label: "Resume", icon: FileText },
  { name: "write", label: "Write", icon: PenLine },
  { name: "gmail", label: "Gmail", icon: Mail },
]

function isHunterVerifiedSkip(node: NodeResult): boolean {
  if (node.status !== "skipped") return false
  if (node.name === "verify") return true
  const n = (node.note ?? "").toLowerCase()
  return n.includes("hunter") || n.includes("verified")
}

function deriveVisualStatus(
  node: NodeResult | undefined,
  nodeIdx: number,
  lastReachedIdx: number,
  pipelineStatus: PipelineStatus,
): VisualStatus {
  if (node) {
    if (node.status === "skipped") {
      return isHunterVerifiedSkip(node) ? "skipped_ok" : "skipped"
    }
    return node.status
  }
  if (pipelineStatus !== "pending" && nodeIdx > lastReachedIdx) {
    return "halted"
  }
  return "idle"
}

function nodeClasses(s: VisualStatus, terminal: PipelineStatus) {
  switch (s) {
    case "success":
    case "skipped_ok":
      return "border-success/50 bg-success/10 text-success"
    case "running":
      return "border-primary/50 bg-primary/10 text-primary"
    case "error":
      return "border-destructive/50 bg-destructive/10 text-destructive"
    case "skipped":
      return "border-border bg-muted/30 text-muted-foreground"
    case "halted":
      return terminal === "bounced" || terminal === "failed"
        ? "border-destructive/30 bg-destructive/5 text-destructive/60 border-dashed"
        : "border-border bg-background text-muted-foreground/50 border-dashed"
    default:
      return "border-border bg-card text-muted-foreground"
  }
}

function badgeClasses(s: VisualStatus) {
  switch (s) {
    case "success":
    case "skipped_ok":
      return "bg-success text-success-foreground"
    case "running":
      return "bg-primary text-primary-foreground"
    case "error":
      return "bg-destructive text-destructive-foreground"
    case "skipped":
      return "bg-muted-foreground/80 text-background"
    case "halted":
      return "bg-background text-muted-foreground/60 border border-dashed border-border"
    default:
      return ""
  }
}

function statusGlyph(s: VisualStatus) {
  switch (s) {
    case "success":
    case "skipped_ok":
      return <Check className="size-2.5" strokeWidth={3} />
    case "running":
      return <Loader2 className="size-2.5 animate-spin" strokeWidth={3} />
    case "error":
      return <X className="size-2.5" strokeWidth={3} />
    case "skipped":
      return <Minus className="size-2.5" strokeWidth={3} />
    case "halted":
      return <Ban className="size-2.5" strokeWidth={2.5} />
    default:
      return null
  }
}

function captionFor(
  s: VisualStatus,
  node: NodeResult | undefined,
  terminal: PipelineStatus,
): string {
  if (s === "skipped_ok") {
    return node?.duration_ms
      ? `${(node.duration_ms / 1000).toFixed(2)}s`
      : "Hunter verified"
  }
  if (node?.duration_ms) return `${(node.duration_ms / 1000).toFixed(2)}s`
  if (s === "running") return node?.note ?? "running"
  if (s === "error") return node?.note ?? "error"
  if (s === "skipped") return node?.note ?? "skipped"
  if (s === "halted") {
    if (terminal === "bounced") return "bounce"
    if (terminal === "no_lead_found") return "no lead"
    if (terminal === "failed") return "failed"
    return "skipped"
  }
  return node?.note ?? ""
}

function connectorClass(a: VisualStatus, b: VisualStatus, terminal: PipelineStatus) {
  const isOk = (s: VisualStatus) =>
    s === "success" || s === "skipped_ok" || s === "skipped"
  if (isOk(a) && (isOk(b) || b === "running")) return "bg-success/60"
  if (a === "running" || b === "running") return "bg-primary/50"
  if (a === "error" || b === "error") return "bg-destructive/40"
  if (a === "halted" || b === "halted") {
    return terminal === "bounced" || terminal === "failed"
      ? "bg-destructive/20"
      : "bg-border/50"
  }
  return "bg-border"
}

export function PipelineDag({
  nodes,
  pipelineStatus = "pending",
  className,
}: {
  nodes?: NodeResult[]
  pipelineStatus?: PipelineStatus
  className?: string
}) {
  const map = new Map((nodes ?? []).map((n) => [n.name, n]))

  let lastReachedIdx = -1
  NODES.forEach((n, i) => {
    if (map.has(n.name)) lastReachedIdx = Math.max(lastReachedIdx, i)
  })

  const statuses: VisualStatus[] = NODES.map((n, i) =>
    deriveVisualStatus(map.get(n.name), i, lastReachedIdx, pipelineStatus),
  )

  return (
    <div
      className={cn(
        "w-full overflow-x-auto rounded-xl border border-border bg-card p-6 scrollbar-thin",
        className,
      )}
    >
      <div className="flex min-w-[720px] items-start">
        {NODES.map((node, i) => {
          const r = map.get(node.name)
          const s = statuses[i]
          const Icon = node.icon
          const caption = captionFor(s, r, pipelineStatus)
          const isLast = i === NODES.length - 1

          return (
            <Fragment key={node.name}>
              <div className="flex w-[92px] shrink-0 flex-col items-center text-center">
                <div className="relative">
                  {s === "running" ? (
                    <span
                      aria-hidden
                      className="absolute -inset-2 animate-pulse rounded-xl bg-primary/20"
                    />
                  ) : null}
                  <div
                    className={cn(
                      "relative flex size-12 items-center justify-center rounded-xl border-2 transition-all duration-200",
                      nodeClasses(s, pipelineStatus),
                    )}
                  >
                    <Icon className="size-5" strokeWidth={1.75} aria-hidden />
                    {s !== "idle" ? (
                      <span
                        className={cn(
                          "absolute -right-1.5 -top-1.5 flex size-5 items-center justify-center rounded-full",
                          badgeClasses(s),
                        )}
                        aria-label={`status: ${s}`}
                      >
                        {statusGlyph(s)}
                      </span>
                    ) : null}
                  </div>
                </div>
                <div
                  className={cn(
                    "mt-2.5 text-xs font-medium",
                    s === "halted" ? "text-muted-foreground/60" : "text-foreground",
                  )}
                >
                  {node.label}
                </div>
                {caption ? (
                  <p
                    className={cn(
                      "mt-1 text-[10px]",
                      s === "skipped_ok"
                        ? "text-success"
                        : s === "error"
                          ? "text-destructive"
                          : s === "running"
                            ? "text-primary"
                            : "text-muted-foreground",
                    )}
                  >
                    {caption}
                  </p>
                ) : null}
              </div>

              {!isLast ? (
                <div className="mt-6 flex h-0.5 flex-1 items-center">
                  <span
                    className={cn(
                      "h-0.5 w-full rounded-full transition-colors",
                      connectorClass(statuses[i], statuses[i + 1], pipelineStatus),
                      statuses[i + 1] === "running" && "animate-pulse",
                    )}
                  />
                </div>
              ) : null}
            </Fragment>
          )
        })}
      </div>
    </div>
  )
}
