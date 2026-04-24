"use client"

import { useCallback, useEffect, useState } from "react"
import { Info, Pause, Play, Plus, Save, X } from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { TriggerBadge } from "@/components/trigger-badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ApiError, scheduler as schedulerApi } from "@/lib/api"
import { useGlobalEvents } from "@/lib/events-context"
import type { ScraperConfig } from "@/lib/types"

const AVAILABLE_SITES = [
  "linkedin",
  "indeed",
  "glassdoor",
  "zip_recruiter",
  "google",
] as const

export default function SchedulerPage() {
  return (
    <AppShell>
      <SchedulerBody />
    </AppShell>
  )
}

function SchedulerBody() {
  const { schedulerState, reloadSchedulerState } = useGlobalEvents()
  const [cfg, setCfg] = useState<ScraperConfig | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null)
  const [newQuery, setNewQuery] = useState("")
  const [newPositive, setNewPositive] = useState("")
  const [newNegative, setNewNegative] = useState("")

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      try {
        const config = await schedulerApi.config()
        if (!cancelled) {
          setCfg(config)
        }
      } catch (err) {
        if (!cancelled) {
          setNotice({
            kind: "error",
            text: err instanceof Error ? err.message : "Failed to load scraper config",
          })
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const running = Boolean(schedulerState?.running)

  const onToggleRun = useCallback(async () => {
    setBusy(true)
    setNotice(null)
    try {
      if (running) {
        await schedulerApi.stop()
      } else {
        await schedulerApi.start()
      }
      await reloadSchedulerState()
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Scheduler control failed",
      })
    } finally {
      setBusy(false)
    }
  }, [running, reloadSchedulerState])

  const onSave = useCallback(async () => {
    if (!cfg) return
    setSaving(true)
    setNotice(null)
    try {
      const saved = await schedulerApi.saveConfig(cfg)
      setCfg(saved)
      setNotice({ kind: "ok", text: "Scraper config saved." })
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Failed to save config",
      })
    } finally {
      setSaving(false)
    }
  }, [cfg])

  const toggleSite = (s: string) =>
    setCfg((c) =>
      c
        ? {
            ...c,
            sites: c.sites.includes(s)
              ? c.sites.filter((x) => x !== s)
              : [...c.sites, s],
          }
        : c,
    )

  if (loading || !cfg) {
    return (
      <div className="flex h-[60vh] w-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading config…</p>
      </div>
    )
  }

  return (
    <>
      <PageHeader
        eyebrow={
          <span className="flex items-center gap-2">
            <TriggerBadge trigger="scheduler" />
            <span>Automation</span>
          </span>
        }
        title="Job scraping scheduler"
        description="Tune how the automatic scraper discovers new jobs. All knobs here map directly to SCRAPER_CONFIG in scraper_config.py. These settings do NOT affect CSV batch runs — those always process every row verbatim."
        actions={
          <>
            <Button
              variant={running ? "outline" : "default"}
              size="sm"
              onClick={onToggleRun}
              disabled={busy}
            >
              {running ? (
                <>
                  <Pause className="size-3.5" /> Pause
                </>
              ) : (
                <>
                  <Play className="size-3.5" /> Resume
                </>
              )}
            </Button>
            <Button size="sm" onClick={onSave} disabled={saving}>
              <Save className="size-3.5" /> {saving ? "Saving" : "Save config"}
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-6 px-6 py-6 md:px-10 md:py-8">
        {notice ? (
          <div
            className={
              notice.kind === "ok"
                ? "rounded-md border border-success/40 bg-success/5 px-4 py-3 text-sm text-success"
                : "rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive"
            }
          >
            {notice.text}
          </div>
        ) : null}

        <div className="flex items-start gap-2 rounded-md border border-border bg-background/40 px-4 py-3 text-xs text-muted-foreground">
          <Info className="mt-0.5 size-3.5 shrink-0" />
          <p>
            <span className="text-foreground">Scope:</span> this page configures the{" "}
            <strong className="text-info">automatic scraper</strong> only. CSV batch runs
            bypass the scheduler entirely — they process every row you upload, even if the
            scraper is paused. Manage batches on the{" "}
            <a href="/csv" className="text-warning hover:underline">
              CSV Run
            </a>{" "}
            page.
          </p>
        </div>

        <div className="grid gap-6 lg:grid-cols-3">
          <Section title="Timing" description="When and how much the scraper pulls.">
            <Field label="Interval (minutes)" hint="How often the scheduler wakes up.">
              <Input
                type="number"
                min={1}
                value={cfg.interval_minutes}
                onChange={(e) =>
                  setCfg({ ...cfg, interval_minutes: Number(e.target.value) })
                }
              />
            </Field>
            <Field label="Hours old" hint="Only consider postings newer than N hours.">
              <Input
                type="number"
                value={cfg.hours_old}
                onChange={(e) => setCfg({ ...cfg, hours_old: Number(e.target.value) })}
              />
            </Field>
            <Field
              label="Results per query"
              hint="Passed as results_wanted to JobSpy."
            >
              <Input
                type="number"
                value={cfg.results_per_query}
                onChange={(e) =>
                  setCfg({ ...cfg, results_per_query: Number(e.target.value) })
                }
              />
            </Field>
          </Section>

          <Section title="Targeting" description="Where and whom to aim at.">
            <Field label="Location">
              <Input
                value={cfg.location}
                onChange={(e) => setCfg({ ...cfg, location: e.target.value })}
              />
            </Field>
            <Field label="Target role" hint="Controls Hunter department filter.">
              <Input
                value={cfg.target_role}
                onChange={(e) => setCfg({ ...cfg, target_role: e.target.value })}
              />
            </Field>
            <Field label="Sources">
              <div className="flex flex-wrap gap-2">
                {AVAILABLE_SITES.map((s) => {
                  const on = cfg.sites.includes(s)
                  return (
                    <button
                      key={s}
                      type="button"
                      onClick={() => toggleSite(s)}
                      className={
                        "rounded-md border px-2.5 py-1 font-mono text-[11px] transition-colors " +
                        (on
                          ? "border-primary/40 bg-primary/10 text-primary"
                          : "border-border bg-background text-muted-foreground hover:text-foreground")
                      }
                    >
                      {s}
                    </button>
                  )
                })}
              </div>
            </Field>
          </Section>

          <Section
            title="Search queries"
            description="Each string is passed to JobSpy."
          >
            <ChipList
              items={cfg.search_queries}
              placeholder='e.g. "associate swe 2026"'
              value={newQuery}
              onChange={setNewQuery}
              onAdd={() => {
                if (!newQuery.trim()) return
                setCfg({ ...cfg, search_queries: [...cfg.search_queries, newQuery.trim()] })
                setNewQuery("")
              }}
              onRemove={(i) =>
                setCfg({
                  ...cfg,
                  search_queries: cfg.search_queries.filter((_, idx) => idx !== i),
                })
              }
            />
          </Section>
        </div>

        <div className="grid gap-6 lg:grid-cols-2">
          <Section
            title="Positive keywords"
            description="Titles / descriptions containing these score higher."
          >
            <ChipList
              items={cfg.positive_keywords}
              placeholder='e.g. "new grad"'
              value={newPositive}
              onChange={setNewPositive}
              tone="primary"
              onAdd={() => {
                if (!newPositive.trim()) return
                setCfg({
                  ...cfg,
                  positive_keywords: [...cfg.positive_keywords, newPositive.trim()],
                })
                setNewPositive("")
              }}
              onRemove={(i) =>
                setCfg({
                  ...cfg,
                  positive_keywords: cfg.positive_keywords.filter((_, idx) => idx !== i),
                })
              }
            />
          </Section>

          <Section
            title="Negative keywords"
            description="Titles matching these are filtered out entirely."
          >
            <ChipList
              items={cfg.negative_keywords}
              placeholder='e.g. "senior"'
              value={newNegative}
              onChange={setNewNegative}
              tone="destructive"
              onAdd={() => {
                if (!newNegative.trim()) return
                setCfg({
                  ...cfg,
                  negative_keywords: [...cfg.negative_keywords, newNegative.trim()],
                })
                setNewNegative("")
              }}
              onRemove={(i) =>
                setCfg({
                  ...cfg,
                  negative_keywords: cfg.negative_keywords.filter((_, idx) => idx !== i),
                })
              }
            />
          </Section>
        </div>
      </div>
    </>
  )
}

function Section({
  title,
  description,
  children,
}: {
  title: string
  description?: string
  children: React.ReactNode
}) {
  return (
    <section className="flex flex-col gap-4 rounded-xl border border-border bg-card p-5">
      <div>
        <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
        {description ? (
          <p className="mt-0.5 text-xs text-muted-foreground">{description}</p>
        ) : null}
      </div>
      <div className="flex flex-col gap-4">{children}</div>
    </section>
  )
}

function Field({
  label,
  hint,
  children,
}: {
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <Label className="text-xs font-medium">{label}</Label>
      {children}
      {hint ? <p className="text-[11px] text-muted-foreground">{hint}</p> : null}
    </div>
  )
}

function ChipList({
  items,
  value,
  onChange,
  onAdd,
  onRemove,
  placeholder,
  tone = "default",
}: {
  items: string[]
  value: string
  onChange: (s: string) => void
  onAdd: () => void
  onRemove: (i: number) => void
  placeholder?: string
  tone?: "default" | "primary" | "destructive"
}) {
  const chipClass =
    tone === "primary"
      ? "border-primary/30 bg-primary/10 text-primary"
      : tone === "destructive"
        ? "border-destructive/30 bg-destructive/10 text-destructive"
        : "border-border bg-background/50 text-foreground"

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <Input
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault()
              onAdd()
            }
          }}
        />
        <Button type="button" size="sm" variant="outline" onClick={onAdd}>
          <Plus className="size-3.5" /> Add
        </Button>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {items.map((t, i) => (
          <span
            key={`${t}-${i}`}
            className={
              "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 font-mono text-[11px] " +
              chipClass
            }
          >
            {t}
            <button
              type="button"
              onClick={() => onRemove(i)}
              className="opacity-60 transition-opacity hover:opacity-100"
              aria-label={`Remove ${t}`}
            >
              <X className="size-3" />
            </button>
          </span>
        ))}
        {items.length === 0 ? (
          <span className="text-xs text-muted-foreground">No entries yet.</span>
        ) : null}
      </div>
    </div>
  )
}
