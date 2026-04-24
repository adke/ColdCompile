import type { ReactNode } from "react"
import { cn } from "@/lib/utils"

export function StatTile({
  label,
  value,
  hint,
  icon,
  accent,
  scope,
  scopeTooltip,
  className,
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon?: ReactNode
  accent?: "default" | "primary" | "warning" | "destructive" | "info" | "success"
  scope?: string
  scopeTooltip?: string
  className?: string
}) {
  const accentClass =
    accent === "primary"
      ? "text-[#635bff]"
      : accent === "warning"
        ? "text-[#e9a603]"
        : accent === "destructive"
          ? "text-[#df1b41]"
          : accent === "info"
            ? "text-[#0073e6]"
            : accent === "success"
              ? "text-[#30b256]"
              : "text-foreground"

  return (
    <div
      className={cn(
        "stripe-card group relative flex flex-col justify-between overflow-hidden p-5 stagger-reveal",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1.5">
          <p className="text-[13px] font-medium text-foreground" style={{ letterSpacing: '-0.01em' }}>
            {label}
          </p>
          {scope ? (
            <span
              className="inline-flex whitespace-nowrap rounded-md px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
              style={{
                backgroundColor: 'var(--muted)',
                color: 'var(--muted-foreground)'
              }}
              title={scopeTooltip}
            >
              {scope}
            </span>
          ) : null}
        </div>
        {icon ? (
          <span
            className="shrink-0 rounded-lg p-2.5 transition-all duration-200 group-hover:bg-primary/10 group-hover:text-primary"
            style={{
              backgroundColor: 'var(--muted)',
              color: 'var(--muted-foreground)',
              transitionTimingFunction: 'cubic-bezier(0.16, 1, 0.3, 1)'
            }}
          >
            {icon}
          </span>
        ) : null}
      </div>
      <div className="mt-4">
        <div className={cn("text-3xl font-bold", accentClass)} style={{ letterSpacing: '-0.02em', lineHeight: 1.1 }}>{value}</div>
      </div>
      {hint ? (
        <p className="mt-2.5 text-[12px] leading-relaxed text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  )
}
