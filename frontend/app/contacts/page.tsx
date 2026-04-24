"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import { Search, Download, RefreshCw } from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { contacts as contactsApi } from "@/lib/api"
import { useGlobalEventListener } from "@/lib/events-context"
import type { ContactedHistory } from "@/lib/types"

export default function ContactsPage() {
  return (
    <AppShell>
      <ContactsBody />
    </AppShell>
  )
}

function ContactsBody() {
  const [contacted, setContacted] = useState<ContactedHistory>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState("")

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const result = await contactsApi.list()
      setContacted(result)
      setError(null)
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load contacts")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  useGlobalEventListener(
    (event) => {
      if (
        event.type === "pipeline_complete" ||
        event.type === "csv_batch_complete" ||
        event.type === "cycle_complete"
      ) {
        void load()
      }
    },
    [load],
  )

  const total = useMemo(
    () => Object.values(contacted).reduce((n, v) => n + v.length, 0),
    [contacted],
  )

  const grouped = useMemo(() => {
    const q = query.trim().toLowerCase()
    return Object.entries(contacted)
      .map(([company, entries]) => {
        const filtered = entries.filter((e) => {
          if (!q) return true
          return (
            company.toLowerCase().includes(q) ||
            (e.name ?? "").toLowerCase().includes(q) ||
            e.email.toLowerCase().includes(q) ||
            (e.position ?? "").toLowerCase().includes(q)
          )
        })
        return [company, filtered] as const
      })
      .filter(([, entries]) => entries.length > 0)
      .sort((a, b) => a[0].localeCompare(b[0]))
  }, [contacted, query])

  return (
    <>
      <PageHeader
        eyebrow="Contact history"
        title="Contacts"
        description={`${total} outreach contacts across ${Object.keys(contacted).length} companies. The pipeline excludes already-contacted emails on every future run.`}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load} disabled={loading}>
              <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
            <Button asChild variant="outline" size="sm">
              <a href={contactsApi.exportUrl()} download="contacted.json">
                <Download className="size-3.5" /> Export JSON
              </a>
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-5 px-6 py-6 md:px-10 md:py-8">
        {error ? (
          <div className="rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {error}
          </div>
        ) : null}

        <div className="flex items-center justify-end">
          <div className="relative">
            <Search className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
            <Input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search companies, names, emails…"
              className="h-9 w-80 pl-7 text-sm"
            />
          </div>
        </div>

        <div className="flex flex-col gap-5">
          {grouped.map(([company, entries]) => (
            <section
              key={company}
              className="overflow-hidden rounded-xl border border-border bg-card"
              aria-label={`${company} contacts`}
            >
              <div className="flex items-center justify-between border-b border-border px-5 py-3.5">
                <div className="flex items-center gap-3">
                  <div className="flex size-8 items-center justify-center rounded-lg bg-primary/10 font-mono text-sm font-medium text-primary">
                    {company.charAt(0)}
                  </div>
                  <div>
                    <h2 className="text-sm font-semibold tracking-tight">{company}</h2>
                    <p className="text-xs text-muted-foreground">
                      {entries.length} contact{entries.length === 1 ? "" : "s"}
                    </p>
                  </div>
                </div>
              </div>

              <ul className="divide-y divide-border">
                {entries.map((e) => (
                  <li
                    key={`${company}-${e.email}`}
                    className="grid grid-cols-[1.4fr_1.8fr_0.8fr_0.7fr_0.6fr] items-center gap-3 px-5 py-3"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">{e.name || "—"}</p>
                      <p className="truncate text-xs text-muted-foreground">
                        {e.position || "—"}
                      </p>
                    </div>
                    <span className="truncate font-mono text-xs">{e.email}</span>
                    <span className="font-mono text-[11px] capitalize text-muted-foreground">
                      via {e.source || "unknown"}
                    </span>
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {e.date}
                    </span>
                    <span
                      className={
                        e.status === "bounced"
                          ? "text-[11px] font-medium text-destructive"
                          : "text-[11px] font-medium text-success"
                      }
                    >
                      {e.status === "bounced" ? "Bounced" : "Contacted"}
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          ))}

          {grouped.length === 0 && !loading ? (
            <div className="rounded-xl border border-dashed border-border bg-card py-16 text-center text-sm text-muted-foreground">
              {total === 0
                ? "No contacts yet. Run a scheduler cycle or CSV batch to populate."
                : "No contacts match your search."}
            </div>
          ) : null}
        </div>
      </div>
    </>
  )
}
