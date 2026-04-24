"use client"

import { useCallback, useState, type ChangeEvent } from "react"
import {
  FileDown,
  FileSpreadsheet,
  Info,
  Play,
  Upload,
} from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { TriggerBadge } from "@/components/trigger-badge"
import { Button } from "@/components/ui/button"
import { ApiError, csv as csvApi } from "@/lib/api"
import { useGlobalEventListener } from "@/lib/events-context"
import type { CsvTarget } from "@/lib/types"

const SAMPLE_CSV = `company_name,target_role,domain
Stripe,Engineering Manager,stripe.com
Linear,Technical Recruiter,linear.app
Harvey,University Recruiter,harvey.ai
`

export default function CsvRunPage() {
  return (
    <AppShell>
      <CsvRunBody />
    </AppShell>
  )
}

function CsvRunBody() {
  const [rows, setRows] = useState<CsvTarget[]>([])
  const [fileName, setFileName] = useState<string | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const [batchId, setBatchId] = useState<string | null>(null)
  const [progress, setProgress] = useState<{
    completed: number
    total: number
    drafted: number
    skipped: number
    failed: number
  } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useGlobalEventListener(
    (event) => {
      if (!batchId) return
      if (event.type === "csv_row_complete" && event.batch_id === batchId) {
        setProgress((prev) => {
          if (!prev) return prev
          return {
            ...prev,
            completed: event.row_index + 1,
            drafted: prev.drafted + (event.status === "drafted" ? 1 : 0),
            skipped:
              prev.skipped +
              (event.status === "no_lead_found" || event.status === "bounced"
                ? 1
                : 0),
            failed:
              prev.failed +
              (event.status !== "drafted" &&
              event.status !== "no_lead_found" &&
              event.status !== "bounced"
                ? 1
                : 0),
          }
        })
      }
      if (event.type === "csv_batch_complete" && event.batch_id === batchId) {
        setBatchId(null)
        setSubmitting(false)
      }
    },
    [batchId],
  )

  const onFile = useCallback((e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    setFile(f)
    setFileName(f.name)
    setError(null)
    const reader = new FileReader()
    reader.onload = () => {
      const text = String(reader.result ?? "")
      const lines = text.split(/\r?\n/).filter(Boolean)
      if (lines.length === 0) return
      const [, ...data] = lines
      const parsed = data.map((line) => {
        const cols = line.split(",").map((s) => s.trim())
        return {
          company_name: cols[0] ?? "",
          target_role: cols[1] ?? "",
          domain: cols[2] ?? "",
        } as CsvTarget
      })
      if (parsed.length) setRows(parsed)
    }
    reader.readAsText(f)
  }, [])

  const invalid = rows.filter(
    (r) => !r.company_name || !r.target_role || !r.domain,
  ).length

  const submit = useCallback(async () => {
    if (!file) return
    setSubmitting(true)
    setError(null)
    try {
      const accepted = await csvApi.runFile(file)
      setBatchId(accepted.batch_id)
      setProgress({
        completed: 0,
        total: accepted.rows,
        drafted: 0,
        skipped: 0,
        failed: 0,
      })
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed to start batch")
      setSubmitting(false)
    }
  }, [file])

  const downloadSample = useCallback(() => {
    const blob = new Blob([SAMPLE_CSV], { type: "text/csv" })
    const url = URL.createObjectURL(blob)
    const a = document.createElement("a")
    a.href = url
    a.download = "targets.sample.csv"
    a.click()
    URL.revokeObjectURL(url)
  }, [])

  return (
    <>
      <PageHeader
        eyebrow={
          <span className="flex items-center gap-2">
            <TriggerBadge trigger="csv" />
            <span>Batch run</span>
          </span>
        }
        title="CSV batch run"
        description="Upload a CSV of target companies to invoke the same 7-node pipeline on each row — on demand, independent of the scheduler. CSV runs never write to scraped_jobs.json; only the resulting drafts land in contacted.json."
        actions={
          <>
            <Button variant="outline" size="sm" onClick={downloadSample}>
              <FileDown className="size-3.5" /> Download sample
            </Button>
            <Button
              size="sm"
              disabled={invalid > 0 || submitting || rows.length === 0 || !file}
              onClick={submit}
            >
              <Play className="size-3.5" />
              {submitting
                ? `Running (${progress?.completed ?? 0}/${progress?.total ?? rows.length})`
                : `Run on ${rows.length} companies`}
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-6 px-6 py-6 md:px-10 md:py-8">
        {error ? (
          <div className="rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {error}
          </div>
        ) : null}

        {progress ? (
          <div className="grid gap-3 rounded-xl border border-primary/30 bg-primary/5 px-5 py-4 text-xs text-foreground sm:grid-cols-5">
            <div>
              <p className="stripe-caption">Progress</p>
              <p className="mt-0.5 font-mono text-sm">
                {progress.completed} / {progress.total}
              </p>
            </div>
            <div>
              <p className="stripe-caption">Drafted</p>
              <p className="mt-0.5 font-mono text-sm text-success">
                {progress.drafted}
              </p>
            </div>
            <div>
              <p className="stripe-caption">Skipped</p>
              <p className="mt-0.5 font-mono text-sm text-warning">
                {progress.skipped}
              </p>
            </div>
            <div>
              <p className="stripe-caption">Failed</p>
              <p className="mt-0.5 font-mono text-sm text-destructive">
                {progress.failed}
              </p>
            </div>
            <div>
              <p className="stripe-caption">Batch</p>
              <p className="mt-0.5 truncate font-mono text-[11px] text-muted-foreground">
                {batchId ?? "complete"}
              </p>
            </div>
          </div>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-3">
          <div className="rounded-xl border border-border bg-card p-5 lg:col-span-1">
            <div className="flex items-center gap-2 text-muted-foreground">
              <Info className="size-4" />
              <h2 className="text-sm font-semibold tracking-tight text-foreground">
                Expected format
              </h2>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              Exactly three columns. No quotes, no trailing commas.{" "}
              <code className="font-mono">domain</code> is optional but
              recommended — the research node uses it verbatim when present.
            </p>
            <pre className="mt-4 overflow-x-auto rounded-md border border-border bg-background/60 p-3 font-mono text-[11px] leading-relaxed text-foreground/80 scrollbar-thin">
              {SAMPLE_CSV.trim()}
            </pre>

            <ul className="mt-4 space-y-1.5 text-xs text-muted-foreground">
              <li>
                <span className="font-mono text-foreground">target_role</span> maps to the
                Hunter department filter (<code className="font-mono">hr</code> /{" "}
                <code className="font-mono">management</code>).
              </li>
              <li>Contacted emails from previous runs are excluded automatically.</li>
            </ul>
          </div>

          <label
            htmlFor="csv-upload"
            className="group flex cursor-pointer flex-col items-center justify-center gap-3 rounded-xl border-2 border-dashed border-border bg-card p-10 text-center transition-all hover:border-primary/60 hover:bg-primary/5 hover:shadow-md lg:col-span-2"
          >
            <div className="flex size-12 items-center justify-center rounded-xl bg-muted text-muted-foreground transition-colors group-hover:bg-primary/10 group-hover:text-primary">
              <Upload className="size-5" />
            </div>
            <div>
              <p className="text-sm font-medium">
                Drop <span className="font-mono">targets.csv</span> here, or click to browse
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {fileName
                  ? `Loaded: ${fileName} · ${rows.length} rows`
                  : "No file selected"}
              </p>
            </div>
            <input
              id="csv-upload"
              type="file"
              accept=".csv,text/csv"
              className="sr-only"
              onChange={onFile}
            />
          </label>
        </div>

        <div className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
            <div className="flex items-center gap-3">
              <FileSpreadsheet className="size-4 text-muted-foreground" />
              <h2 className="text-sm font-semibold tracking-tight">Preview</h2>
              <span className="rounded-md border border-border bg-background/40 px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
                {rows.length} rows
              </span>
              {invalid > 0 ? (
                <span className="rounded-md border border-destructive/40 bg-destructive/10 px-2 py-0.5 font-mono text-[10px] text-destructive">
                  {invalid} invalid
                </span>
              ) : null}
            </div>
          </div>

          <div className="grid grid-cols-[2fr_2fr_2fr_0.5fr] gap-3 border-b border-border bg-background/40 px-5 py-2 text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            <span>company_name</span>
            <span>target_role</span>
            <span>domain</span>
            <span className="text-right">Row</span>
          </div>

          <ul className="max-h-[480px] divide-y divide-border overflow-y-auto scrollbar-thin">
            {rows.length === 0 ? (
              <li className="px-5 py-10 text-center text-sm text-muted-foreground">
                Upload a CSV to preview.
              </li>
            ) : (
              rows.map((row, i) => (
                <li
                  key={`${row.company_name}-${i}`}
                  className="grid grid-cols-[2fr_2fr_2fr_0.5fr] gap-3 px-5 py-2.5 font-mono text-xs"
                >
                  <span className={!row.company_name ? "text-destructive" : ""}>
                    {row.company_name || "— missing"}
                  </span>
                  <span
                    className={
                      !row.target_role ? "text-destructive" : "text-muted-foreground"
                    }
                  >
                    {row.target_role || "— missing"}
                  </span>
                  <span
                    className={!row.domain ? "text-destructive" : "text-muted-foreground"}
                  >
                    {row.domain || "— missing"}
                  </span>
                  <span className="text-right text-muted-foreground">{i + 1}</span>
                </li>
              ))
            )}
          </ul>
        </div>
      </div>
    </>
  )
}
