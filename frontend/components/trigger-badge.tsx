import { CalendarClock, FileSpreadsheet } from "lucide-react"
import { cn } from "@/lib/utils"
import type { TriggerSource } from "@/lib/types"

export function TriggerBadge({
  trigger,
  className,
  compact = false,
}: {
  trigger: TriggerSource
  className?: string
  compact?: boolean
}) {
  const isScheduler = trigger === "scheduler"
  const Icon = isScheduler ? CalendarClock : FileSpreadsheet
  const label = isScheduler ? "Scheduler" : "CSV batch"
  const tone = isScheduler
    ? "border-info/30 bg-info/10 text-info"
    : "border-warning/30 bg-warning/10 text-warning"

  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-medium uppercase tracking-wide transition-colors",
        compact ? "text-[9px]" : "text-[10px]",
        tone,
        className,
      )}
      title={
        isScheduler
          ? "Auto job scraper"
          : "Manual CSV batch"
      }
    >
      <Icon className={compact ? "size-2.5" : "size-3"} aria-hidden />
      {label}
    </span>
  )
}
