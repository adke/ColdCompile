"use client"

import { type CSSProperties, useEffect, useRef, useState } from "react"
import { cn } from "@/lib/utils"

/**
 * Live-ticking countdown. Updates every second.
 * The target is captured on mount, then re-synced when `secondsRemaining`
 * shifts by more than ~2s (avoids jitter while still tracking heartbeats).
 */
export function Countdown({
  secondsRemaining,
  className,
  prefix,
  paused = false,
  style,
}: {
  secondsRemaining: number | null | undefined
  className?: string
  prefix?: string
  paused?: boolean
  style?: CSSProperties
}) {
  const value = typeof secondsRemaining === "number" ? Math.max(0, secondsRemaining) : 0

  const [target, setTarget] = useState(() => Date.now() + value * 1000)
  const [now, setNow] = useState<number>(() => Date.now())
  const lastSync = useRef(value)

  useEffect(() => {
    if (Math.abs(value - lastSync.current) > 2) {
      setTarget(Date.now() + value * 1000)
      lastSync.current = value
    }
  }, [value])

  useEffect(() => {
    if (paused) return
    const id = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(id)
  }, [paused])

  if (paused) {
    return (
      <span className={cn("font-mono", className)} style={style}>
        Paused
      </span>
    )
  }

  const diff = Math.max(0, Math.floor((target - now) / 1000))
  const h = Math.floor(diff / 3600)
  const m = Math.floor((diff % 3600) / 60)
  const s = diff % 60

  const label =
    diff <= 0
      ? "running now…"
      : h > 0
        ? `${h}h ${String(m).padStart(2, "0")}m ${String(s).padStart(2, "0")}s`
        : `${m}m ${String(s).padStart(2, "0")}s`

  return (
    <span className={cn("font-mono tabular-nums", className)} style={style}>
      {prefix ? `${prefix} ` : null}
      {label}
    </span>
  )
}
