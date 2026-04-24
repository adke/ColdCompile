"use client"

import { use, useCallback, useEffect, useState } from "react"
import { AlertTriangle, RefreshCw } from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { LiveJobDetail } from "@/components/live-job-detail"
import { Button } from "@/components/ui/button"
import { ApiError, jobs } from "@/lib/api"
import type { ScrapedJob } from "@/lib/types"

export default function JobDetailPage({
  params,
}: {
  params: Promise<{ id: string }>
}) {
  const { id } = use(params)
  return (
    <AppShell>
      <JobDetailBody id={id} />
    </AppShell>
  )
}

function JobDetailBody({ id }: { id: string }) {
  const [job, setJob] = useState<ScrapedJob | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [missing, setMissing] = useState(false)

  const load = useCallback(async () => {
    try {
      const result = await jobs.get(id)
      setJob(result)
      setError(null)
      setMissing(false)
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setMissing(true)
      } else {
        setError(err instanceof Error ? err.message : "Failed to load job")
      }
    }
  }, [id])

  useEffect(() => {
    void load()
  }, [load])

  if (missing) {
    return (
      <div className="flex h-[60vh] w-full flex-col items-center justify-center gap-3 px-6 text-center">
        <AlertTriangle className="size-8 text-muted-foreground" />
        <p className="text-sm text-muted-foreground">
          Job <span className="font-mono text-foreground">{id}</span> wasn&apos;t found in the store.
        </p>
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex h-[60vh] w-full flex-col items-center justify-center gap-3 px-6 text-center">
        <p className="text-sm text-destructive">{error}</p>
        <Button variant="outline" size="sm" onClick={load}>
          <RefreshCw className="size-3.5" /> Retry
        </Button>
      </div>
    )
  }

  if (!job) {
    return (
      <div className="flex h-[60vh] w-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading job…</p>
      </div>
    )
  }

  return <LiveJobDetail initialJob={job} onJobChange={setJob} />
}
