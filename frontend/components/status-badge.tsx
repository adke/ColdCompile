import { cn } from "@/lib/utils"
import type { JobStatus } from "@/lib/types"

const STYLES: Record<JobStatus, { label: string; dot: string; text: string; bg: string }> = {
  new: {
    label: "New",
    dot: "bg-info",
    text: "text-info",
    bg: "bg-info/10 border-info/30",
  },
  processing: {
    label: "Processing",
    dot: "bg-primary animate-pulse",
    text: "text-primary",
    bg: "bg-primary/10 border-primary/30",
  },
  drafted: {
    label: "Drafted",
    dot: "bg-success",
    text: "text-success",
    bg: "bg-success/10 border-success/30",
  },
  skipped: {
    label: "Skipped",
    dot: "bg-muted-foreground/60",
    text: "text-muted-foreground",
    bg: "bg-muted/50 border-border",
  },
  failed: {
    label: "Failed",
    dot: "bg-destructive",
    text: "text-destructive",
    bg: "bg-destructive/10 border-destructive/30",
  },
}

export function StatusBadge({
  status,
  label,
  className,
}: {
  status: JobStatus
  label?: string
  className?: string
}) {
  const s = STYLES[status]
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
        s.text,
        s.bg,
        className,
      )}
    >
      <span className={cn("inline-block size-1.5 rounded-full", s.dot)} aria-hidden />
      {label ?? s.label}
    </span>
  )
}
