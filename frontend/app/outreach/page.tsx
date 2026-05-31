"use client"

import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"
import {
  ArrowLeft,
  Building2,
  Check,
  ChevronDown,
  ChevronsDownUp,
  ChevronsUpDown,
  Copy,
  History,
  Inbox,
  LayoutTemplate,
  Loader2,
  Mail,
  PenLine,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"
import { ApiError, outreach as outreachApi } from "@/lib/api"
import { useGlobalEventListener } from "@/lib/events-context"
import type { OutreachContact, OutreachTouch, OutreachTouchKind } from "@/lib/types"

const TEXTAREA_CLASS =
  "w-full min-h-[1rem] rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none transition-[color,box-shadow] placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] disabled:cursor-not-allowed disabled:opacity-50"

type StatusFilter = "all" | "contacted" | "uncontacted" | "bounced"
type DetailTab = "compose" | "history"

type PromptTemplate = {
  id: string
  title: string
  description: string
  /** Which compose modes this template is relevant for. */
  applies: OutreachTouchKind | "both"
  prompt: string
}

// Hardcoded starter prompts for the compose panel. These are intentionally
// kept in the frontend for now; a full prompt library backed by the backend
// will replace this later. The initial-mode prompts follow Adish's cold-email
// drafting playbook, and are layered on top of the backend system prompt as
// high-priority "additional instructions".
const PROMPT_TEMPLATES: PromptTemplate[] = [
  {
    id: "specific-role",
    title: "Specific role + job link",
    description: "Anchor on a role I applied to and its posting.",
    applies: "initial",
    prompt:
      "I'm reaching out about a specific role I've applied for.\nJob Title: [INSERT_JOB_TITLE]\nJob Link: [INSERT_JOB_LINK]\n\nReference this exact role and link naturally in the opening, and tie my interest to one concrete thing this company builds. Map my single most relevant internship (and optionally one project) directly onto the core requirements of this posting so it's clear I've already solved a similar problem, and include a real outcome rather than a list of tasks. Keep it to 4-5 sentences across 2-3 short paragraphs, note that my resume is attached, and close with a soft, low-pressure ask to stay on their radar for this role.",
  },
  {
    id: "general-newgrad",
    title: "General new-grad interest",
    description: "No specific role — broad full-time SWE interest.",
    applies: "initial",
    prompt:
      "No specific role for this one — this is general full-time new grad software engineering interest. Open with who I am (fourth-year Computer Engineering student at the University of Waterloo) and one genuine, company-specific reason I'm interested in what they're building. Highlight one relevant internship with a concrete outcome, and only add one project if it clearly strengthens the fit. Keep it to 4-5 sentences, mention my attached resume, and close with a warm, low-pressure note about staying on their radar for full-time new grad software engineering roles.",
  },
  {
    id: "recipient-recruiter",
    title: "Recruiter / talent lead",
    description: "Polished, role-fit focused, professional CTA.",
    applies: "initial",
    prompt:
      "The recipient is a recruiter or talent lead, so keep the tone polished and straightforward and focus on role fit. Lead with clear interest in the position, point to one relevant internship with a concrete outcome that matches what the role needs, mention my attached resume, and end with a professional, low-pressure ask to connect or be pointed in the right direction. 4-5 sentences max.",
  },
  {
    id: "recipient-founder",
    title: "Founder / co-founder",
    description: "Confident, entrepreneurial, product + ownership.",
    applies: "initial",
    prompt:
      "The recipient is a founder or co-founder, so the tone should be confident, direct, and slightly entrepreneurial. Emphasize genuine interest in the product, ability to build quickly, ownership, and startup-style engineering. Anchor on one relevant internship or project with real impact that maps to what they're building. Keep it to 4-5 sentences, mention my attached resume, and close with a soft ask to stay on their radar.",
  },
  {
    id: "recipient-cto",
    title: "CTO / engineering leader",
    description: "Technical but concise; systems & AI alignment.",
    applies: "initial",
    prompt:
      "The recipient is a CTO or engineering leader, so the tone should be technical but concise. Emphasize technical relevance, engineering ownership, and AI/systems or product-engineering experience that aligns with their technical direction. Use precise phrasing from one relevant internship or project that proves I've solved a similar problem, with a clear outcome. 4-5 sentences max, mention my attached resume, and end with a low-pressure ask to connect.",
  },
  {
    id: "recipient-engineer",
    title: "Software / founding engineer",
    description: "Conversational; shared technical curiosity.",
    applies: "initial",
    prompt:
      "The recipient is a software engineer or founding engineer, so the tone should be conversational and respectful. Lead with genuine curiosity about what they're building and a shared technical interest, then mention one relevant hands-on engineering experience with a concrete outcome. Keep it to 4-5 sentences, mention my attached resume, and close with a soft request to connect or be pointed in the right direction.",
  },
  {
    id: "gentle-nudge",
    title: "Gentle nudge",
    description: "Polite reminder that restates my interest.",
    applies: "follow_up",
    prompt:
      "Write a short, polite follow-up to my previous email. Acknowledge they're busy, restate my interest in one sentence, and gently repeat the ask. Keep it under 80 words and warm in tone.",
  },
  {
    id: "new-value",
    title: "Add new value",
    description: "Share an update so it isn't a repeat.",
    applies: "follow_up",
    prompt:
      "Follow up by sharing something new since my last email — a relevant update, a useful article, or recent progress on a project — so the message adds value instead of just repeating the previous ask.",
  },
  {
    id: "quick-question",
    title: "Quick question",
    description: "One easy-to-answer question to re-engage.",
    applies: "follow_up",
    prompt:
      "Follow up with a single, specific, easy-to-answer question that re-engages the conversation without requiring much effort to reply. Keep it light and brief.",
  },
  {
    id: "final-check-in",
    title: "Final check-in",
    description: "No-pressure last touch that keeps the door open.",
    applies: "follow_up",
    prompt:
      "Write a brief, no-pressure final follow-up. Make it easy to say no, let them know I'll stop reaching out for now, but keep the door open for the future. Stay gracious and concise.",
  },
]

const STATUS_LABELS: Record<StatusFilter, string> = {
  all: "All",
  contacted: "Contacted",
  uncontacted: "Not contacted",
  bounced: "Bounced",
}

const contactKey = (c: { company: string; email: string }) =>
  `${c.company}|${c.email}`

function contactStatus(c: OutreachContact): "bounced" | "contacted" | "uncontacted" {
  if (c.last_status === "bounced") return "bounced"
  return c.touch_count > 0 ? "contacted" : "uncontacted"
}

function titleCase(value: string) {
  if (!value) return "Unknown"
  return value.charAt(0).toUpperCase() + value.slice(1)
}

export default function OutreachPage() {
  return (
    <AppShell>
      <OutreachBody />
    </AppShell>
  )
}

function OutreachBody() {
  const [contacts, setContacts] = useState<OutreachContact[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState("")
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all")
  const [sourceFilter, setSourceFilter] = useState<string>("all")
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [showAdd, setShowAdd] = useState(false)
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set())

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const result = await outreachApi.list()
      setContacts(result)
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

  const sources = useMemo(() => {
    const set = new Set<string>()
    for (const c of contacts) set.add(c.source || "unknown")
    return Array.from(set).sort()
  }, [contacts])

  const statusCounts = useMemo(() => {
    const base: Record<StatusFilter, number> = {
      all: contacts.length,
      contacted: 0,
      uncontacted: 0,
      bounced: 0,
    }
    for (const c of contacts) base[contactStatus(c)] += 1
    return base
  }, [contacts])

  const filtersActive =
    query.trim() !== "" || statusFilter !== "all" || sourceFilter !== "all"

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return contacts.filter((c) => {
      if (statusFilter !== "all" && contactStatus(c) !== statusFilter) return false
      if (sourceFilter !== "all" && (c.source || "unknown") !== sourceFilter)
        return false
      if (!q) return true
      return (
        c.company.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.email.toLowerCase().includes(q) ||
        c.position.toLowerCase().includes(q)
      )
    })
  }, [contacts, query, statusFilter, sourceFilter])

  const groups = useMemo(() => {
    const map = new Map<string, OutreachContact[]>()
    for (const c of filtered) {
      const arr = map.get(c.company)
      if (arr) arr.push(c)
      else map.set(c.company, [c])
    }
    return Array.from(map, ([company, items]) => ({ company, items })).sort(
      (a, b) => a.company.localeCompare(b.company),
    )
  }, [filtered])

  const selected = useMemo(
    () => contacts.find((c) => contactKey(c) === selectedKey) ?? null,
    [contacts, selectedKey],
  )

  const toggleCompany = useCallback((company: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev)
      if (next.has(company)) next.delete(company)
      else next.add(company)
      return next
    })
  }, [])

  const allCollapsed =
    groups.length > 0 && groups.every((g) => collapsed.has(g.company))

  const toggleAll = useCallback(() => {
    setCollapsed(() =>
      allCollapsed ? new Set() : new Set(groups.map((g) => g.company)),
    )
  }, [allCollapsed, groups])

  const handleAdded = useCallback(
    (contact: OutreachContact) => {
      setShowAdd(false)
      setSelectedKey(contactKey(contact))
      // Make sure the new contact is visible regardless of active filters.
      setQuery("")
      setStatusFilter("all")
      setSourceFilter("all")
      void load()
    },
    [load],
  )

  return (
    <div className="flex flex-col lg:h-screen lg:overflow-hidden">
      <PageHeader
        eyebrow="Smart outreach"
        title="Outreach"
        description={`Track everyone you have contacted, grouped by company. Review past emails and draft initial or follow-up messages with the LLM. ${contacts.length} contact${contacts.length === 1 ? "" : "s"} across ${new Set(contacts.map((c) => c.company)).size} compan${new Set(contacts.map((c) => c.company)).size === 1 ? "y" : "ies"}.`}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load} disabled={loading}>
              <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
            <Button size="sm" onClick={() => setShowAdd(true)}>
              <Plus className="size-3.5" /> Add contact
            </Button>
          </>
        }
      />

      <div className="flex flex-col gap-4 px-4 py-4 md:px-6 lg:flex-1 lg:min-h-0 lg:overflow-hidden lg:px-8 lg:py-6">
        {error ? (
          <div className="shrink-0 rounded-md border border-destructive/40 bg-destructive/5 px-4 py-3 text-sm text-destructive">
            {error}
          </div>
        ) : null}

        <div className="grid grid-cols-1 gap-4 lg:min-h-0 lg:flex-1 lg:grid-cols-[minmax(0,360px)_minmax(0,1fr)]">
          <ContactList
            groups={groups}
            loading={loading}
            total={contacts.length}
            query={query}
            onQueryChange={setQuery}
            statusFilter={statusFilter}
            onStatusChange={setStatusFilter}
            statusCounts={statusCounts}
            sources={sources}
            sourceFilter={sourceFilter}
            onSourceChange={setSourceFilter}
            collapsed={collapsed}
            forceExpanded={filtersActive}
            onToggleCompany={toggleCompany}
            onToggleAll={toggleAll}
            allCollapsed={allCollapsed}
            selectedKey={selectedKey}
            onSelect={(c) => setSelectedKey(contactKey(c))}
            hiddenOnMobile={Boolean(selected)}
          />

          <div
            className={cn(
              "min-h-0 lg:h-full",
              selected ? "block" : "hidden lg:block",
            )}
          >
            {selected ? (
              <ContactDetail
                key={contactKey(selected)}
                contact={selected}
                onBack={() => setSelectedKey(null)}
                onTouchSaved={load}
              />
            ) : (
              <EmptyDetail />
            )}
          </div>
        </div>
      </div>

      {showAdd ? (
        <Modal onClose={() => setShowAdd(false)}>
          <AddContactForm onCancel={() => setShowAdd(false)} onAdded={handleAdded} />
        </Modal>
      ) : null}
    </div>
  )
}

function ContactList({
  groups,
  loading,
  total,
  query,
  onQueryChange,
  statusFilter,
  onStatusChange,
  statusCounts,
  sources,
  sourceFilter,
  onSourceChange,
  collapsed,
  forceExpanded,
  onToggleCompany,
  onToggleAll,
  allCollapsed,
  selectedKey,
  onSelect,
  hiddenOnMobile,
}: {
  groups: { company: string; items: OutreachContact[] }[]
  loading: boolean
  total: number
  query: string
  onQueryChange: (q: string) => void
  statusFilter: StatusFilter
  onStatusChange: (s: StatusFilter) => void
  statusCounts: Record<StatusFilter, number>
  sources: string[]
  sourceFilter: string
  onSourceChange: (s: string) => void
  collapsed: Set<string>
  forceExpanded: boolean
  onToggleCompany: (company: string) => void
  onToggleAll: () => void
  allCollapsed: boolean
  selectedKey: string | null
  onSelect: (c: OutreachContact) => void
  hiddenOnMobile: boolean
}) {
  const shown = groups.reduce((n, g) => n + g.items.length, 0)

  return (
    <aside
      className={cn(
        "flex min-h-0 flex-col overflow-hidden rounded-xl border border-border bg-card lg:h-full",
        hiddenOnMobile ? "hidden lg:flex" : "flex",
      )}
    >
      <div className="flex shrink-0 flex-col gap-3 border-b border-border p-3">
        <div className="relative">
          <Search className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Search names, emails, positions…"
            className="h-9 w-full pl-7 text-sm"
          />
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(Object.keys(STATUS_LABELS) as StatusFilter[]).map((s) => {
            const active = statusFilter === s
            return (
              <button
                key={s}
                type="button"
                onClick={() => onStatusChange(s)}
                className={cn(
                  "inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
                  active
                    ? "border-primary/40 bg-primary/10 text-primary"
                    : "border-border bg-card text-muted-foreground hover:text-foreground",
                )}
              >
                {STATUS_LABELS[s]}
                <span className="font-mono text-[10px] opacity-80">
                  {statusCounts[s]}
                </span>
              </button>
            )
          })}
        </div>

        <div className="flex items-center gap-2">
          <select
            value={sourceFilter}
            onChange={(e) => onSourceChange(e.target.value)}
            className="h-8 flex-1 rounded-md border border-input bg-transparent px-2 text-xs text-foreground shadow-xs outline-none transition-[color,box-shadow] focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px]"
            aria-label="Filter by source"
          >
            <option value="all">All sources</option>
            {sources.map((s) => (
              <option key={s} value={s}>
                {titleCase(s)}
              </option>
            ))}
          </select>
          <button
            type="button"
            onClick={onToggleAll}
            disabled={groups.length === 0}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-border px-2.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground disabled:opacity-50"
            title={allCollapsed ? "Expand all companies" : "Collapse all companies"}
          >
            {allCollapsed ? (
              <ChevronsUpDown className="size-3.5" />
            ) : (
              <ChevronsDownUp className="size-3.5" />
            )}
            {allCollapsed ? "Expand" : "Collapse"}
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-2 scrollbar-thin">
        {loading && total === 0 ? (
          <ListSkeleton />
        ) : groups.length === 0 ? (
          <div className="px-3 py-12 text-center text-sm text-muted-foreground">
            {total === 0
              ? "No contacts yet. Add one or run a scrape/CSV batch."
              : "No contacts match these filters."}
          </div>
        ) : (
          <div className="flex flex-col gap-1">
            {groups.map(({ company, items }) => {
              const isOpen = forceExpanded || !collapsed.has(company)
              const touches = items.reduce((n, c) => n + c.touch_count, 0)
              return (
                <div key={company}>
                  <button
                    type="button"
                    onClick={() => onToggleCompany(company)}
                    className="flex w-full items-center gap-2 rounded-lg px-2 py-2 text-left transition-colors hover:bg-accent"
                  >
                    <ChevronDown
                      className={cn(
                        "size-4 shrink-0 text-muted-foreground transition-transform",
                        isOpen ? "" : "-rotate-90",
                      )}
                    />
                    <div className="flex size-7 shrink-0 items-center justify-center rounded-md bg-primary/10 font-mono text-xs font-semibold text-primary">
                      {company.charAt(0).toUpperCase() || "?"}
                    </div>
                    <span className="min-w-0 flex-1 truncate text-sm font-semibold">
                      {company}
                    </span>
                    <span className="flex shrink-0 items-center gap-1 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                      <span>{items.length}</span>
                      {touches > 0 ? (
                        <span className="flex items-center gap-0.5 border-l border-border/80 pl-1.5 text-foreground/70">
                          <Mail className="size-2.5" aria-hidden />
                          {touches}
                        </span>
                      ) : null}
                    </span>
                  </button>

                  {isOpen ? (
                    <ul className="mb-1 ml-3 flex flex-col gap-1 border-l border-border pl-2">
                      {items.map((c) => (
                        <li key={contactKey(c)}>
                          <ContactRow
                            contact={c}
                            active={contactKey(c) === selectedKey}
                            onSelect={() => onSelect(c)}
                          />
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </div>
              )
            })}
          </div>
        )}
      </div>

      <div className="shrink-0 border-t border-border px-3 py-2 text-[11px] text-muted-foreground">
        Showing {shown} of {total} contact{total === 1 ? "" : "s"}
      </div>
    </aside>
  )
}

function ContactRow({
  contact,
  active,
  onSelect,
}: {
  contact: OutreachContact
  active: boolean
  onSelect: () => void
}) {
  const status = contactStatus(contact)
  return (
    <button
      type="button"
      onClick={onSelect}
      className={cn(
        "flex w-full flex-col gap-0.5 rounded-lg border px-3 py-2 text-left transition-colors",
        active
          ? "border-primary/40 bg-primary/5"
          : "border-transparent hover:border-border hover:bg-accent",
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <span className="truncate text-sm font-medium">
          {contact.name || contact.email || "Unknown"}
        </span>
        <ContactStatusBadge contact={contact} status={status} />
      </div>
      <div className="flex items-center justify-between gap-2">
        <span className="truncate font-mono text-[11px] text-muted-foreground">
          {contact.email || "—"}
        </span>
        {contact.last_contacted ? (
          <span className="shrink-0 font-mono text-[10px] text-muted-foreground">
            {contact.last_contacted}
          </span>
        ) : null}
      </div>
      {contact.position ? (
        <span className="truncate text-[11px] text-muted-foreground">
          {contact.position}
        </span>
      ) : null}
    </button>
  )
}

function ContactStatusBadge({
  contact,
  status,
}: {
  contact: OutreachContact
  status: "bounced" | "contacted" | "uncontacted"
}) {
  if (status === "bounced") {
    return (
      <span className="shrink-0 rounded-full border border-destructive/30 bg-destructive/10 px-2 py-0.5 text-[10px] font-medium text-destructive">
        Bounced
      </span>
    )
  }
  if (status === "uncontacted") {
    return (
      <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
        New
      </span>
    )
  }
  return (
    <span className="flex shrink-0 items-center gap-1 rounded-full border border-success/30 bg-success/10 px-2 py-0.5 text-[10px] font-medium text-success">
      <Mail className="size-2.5" aria-hidden />
      {contact.touch_count}
    </span>
  )
}

function ListSkeleton() {
  return (
    <div className="flex flex-col gap-2 p-1">
      {Array.from({ length: 6 }).map((_, i) => (
        <div
          key={i}
          className="h-16 animate-shimmer rounded-lg border border-border bg-card"
        />
      ))}
    </div>
  )
}

function EmptyDetail() {
  return (
    <div className="flex h-full min-h-[20rem] flex-col items-center justify-center gap-3 rounded-xl border border-dashed border-border bg-card text-center text-sm text-muted-foreground">
      <div className="flex size-12 items-center justify-center rounded-full bg-muted">
        <Inbox className="size-5 text-muted-foreground" />
      </div>
      <p className="max-w-xs px-6">
        Select a contact to view their history and compose an email.
      </p>
    </div>
  )
}

function Modal({
  onClose,
  children,
}: {
  onClose: () => void
  children: React.ReactNode
}) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose()
    }
    document.addEventListener("keydown", onKey)
    const prev = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => {
      document.removeEventListener("keydown", onKey)
      document.body.style.overflow = prev
    }
  }, [onClose])

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4 backdrop-blur-sm"
      onClick={onClose}
      role="presentation"
    >
      <div
        className="mt-[8vh] w-full max-w-lg"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
      >
        {children}
      </div>
    </div>
  )
}

function AddContactForm({
  onCancel,
  onAdded,
}: {
  onCancel: () => void
  onAdded: (contact: OutreachContact) => void
}) {
  const [company, setCompany] = useState("")
  const [name, setName] = useState("")
  const [email, setEmail] = useState("")
  const [position, setPosition] = useState("")
  const [domain, setDomain] = useState("")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const canSave = company.trim() !== "" && email.trim() !== ""

  const save = async () => {
    if (!canSave) return
    setSaving(true)
    setError(null)
    try {
      const contact = await outreachApi.addContact({
        company: company.trim(),
        name: name.trim(),
        email: email.trim(),
        position: position.trim(),
        domain: domain.trim(),
      })
      onAdded(contact)
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : err instanceof Error
            ? err.message
            : "Failed to add contact",
      )
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="rounded-xl border border-border bg-card p-5 shadow-[var(--shadow-card)]">
      <div className="mb-4 flex items-center justify-between">
        <h2 className="text-sm font-semibold">Add a contact</h2>
        <Button variant="ghost" size="icon-sm" onClick={onCancel} aria-label="Close">
          <X className="size-4" />
        </Button>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Field label="Company *">
          <Input value={company} onChange={(e) => setCompany(e.target.value)} placeholder="Stripe" />
        </Field>
        <Field label="Email *">
          <Input value={email} onChange={(e) => setEmail(e.target.value)} placeholder="jane@stripe.com" />
        </Field>
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Jane Doe" />
        </Field>
        <Field label="Position">
          <Input value={position} onChange={(e) => setPosition(e.target.value)} placeholder="Engineering Manager" />
        </Field>
        <Field label="Company domain">
          <Input value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="stripe.com" />
        </Field>
      </div>

      {error ? <p className="mt-3 text-xs text-destructive">{error}</p> : null}

      <div className="mt-4 flex items-center gap-2">
        <Button size="sm" onClick={save} disabled={!canSave || saving}>
          {saving ? <Loader2 className="size-3.5 animate-spin" /> : <Plus className="size-3.5" />}
          Add contact
        </Button>
        <Button variant="outline" size="sm" onClick={onCancel} disabled={saving}>
          Cancel
        </Button>
      </div>
    </div>
  )
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      {children}
    </label>
  )
}

function ContactDetail({
  contact,
  onBack,
  onTouchSaved,
}: {
  contact: OutreachContact
  onBack: () => void
  onTouchSaved: () => Promise<void> | void
}) {
  const [tab, setTab] = useState<DetailTab>("compose")
  const [mode, setMode] = useState<OutreachTouchKind>(
    contact.touch_count > 0 ? "follow_up" : "initial",
  )
  const [prompt, setPrompt] = useState("")
  const [generating, setGenerating] = useState(false)
  const [composeError, setComposeError] = useState<string | null>(null)
  const [subject, setSubject] = useState("")
  const [body, setBody] = useState("")
  const [hasDraft, setHasDraft] = useState(false)
  const [drafting, setDrafting] = useState(false)
  const [draftError, setDraftError] = useState<string | null>(null)
  const [draftOk, setDraftOk] = useState<string | null>(null)
  const [copied, setCopied] = useState<string | null>(null)

  const scrollRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: 0 })
  }, [tab])

  const copy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(key)
      setTimeout(() => setCopied((c) => (c === key ? null : c)), 1500)
    } catch {
      /* clipboard unavailable */
    }
  }

  const generate = async () => {
    setGenerating(true)
    setComposeError(null)
    setDraftOk(null)
    try {
      const resp = await outreachApi.compose({
        company: contact.company,
        name: contact.name,
        email: contact.email,
        position: contact.position,
        domain: contact.domain,
        mode,
        prompt: prompt.trim() || undefined,
      })
      setSubject(resp.subject)
      setBody(resp.body)
      setHasDraft(true)
    } catch (err) {
      setComposeError(err instanceof Error ? err.message : "Failed to compose email")
    } finally {
      setGenerating(false)
    }
  }

  const createDraft = async () => {
    setDrafting(true)
    setDraftError(null)
    setDraftOk(null)
    try {
      const resp = await outreachApi.draft({
        company: contact.company,
        name: contact.name,
        email: contact.email,
        position: contact.position,
        domain: contact.domain,
        subject,
        body,
        mode,
        prompt: prompt.trim() || null,
      })
      setDraftOk(resp.gmail_draft_id || "created")
      await onTouchSaved()
    } catch (err) {
      setDraftError(err instanceof Error ? err.message : "Failed to create Gmail draft")
    } finally {
      setDrafting(false)
    }
  }

  return (
    <div
      ref={scrollRef}
      className="flex h-full min-h-0 flex-col overflow-hidden rounded-xl border border-border bg-card lg:overflow-y-auto scrollbar-thin"
    >
      <div className="sticky top-0 z-10 border-b border-border bg-card/95 backdrop-blur-sm">
        <div className="flex items-start justify-between gap-3 p-5">
          <div className="flex min-w-0 items-start gap-3">
            <button
              type="button"
              onClick={onBack}
              className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-md border border-border text-muted-foreground transition-colors hover:text-foreground lg:hidden"
              aria-label="Back to contacts"
            >
              <ArrowLeft className="size-4" />
            </button>
            <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-primary/10 font-mono text-base font-semibold text-primary">
              {(contact.company.charAt(0) || "?").toUpperCase()}
            </div>
            <div className="min-w-0">
              <h2 className="truncate text-base font-semibold">
                {contact.name || contact.email || "Unknown"}
              </h2>
              <p className="flex items-center gap-1.5 truncate text-sm text-muted-foreground">
                <Building2 className="size-3.5 shrink-0" />
                {contact.company}
                {contact.position ? ` · ${contact.position}` : ""}
              </p>
              <p className="mt-0.5 truncate font-mono text-xs text-muted-foreground">
                {contact.email || "no email on file"}
              </p>
            </div>
          </div>
          <span className="shrink-0 rounded-full bg-muted px-2.5 py-1 text-[11px] font-medium capitalize text-muted-foreground">
            via {contact.source || "unknown"}
          </span>
        </div>

        <div className="flex gap-1 px-5 pb-3">
          <TabButton
            active={tab === "compose"}
            onClick={() => setTab("compose")}
            icon={<PenLine className="size-3.5" />}
          >
            Compose
          </TabButton>
          <TabButton
            active={tab === "history"}
            onClick={() => setTab("history")}
            icon={<History className="size-3.5" />}
          >
            History
            <span className="ml-1 font-mono text-[10px] opacity-80">
              {contact.touches.length}
            </span>
          </TabButton>
        </div>
      </div>

      <div className="flex-1 p-5">
        {tab === "compose" ? (
          <ComposePanel
            mode={mode}
            onModeChange={setMode}
            prompt={prompt}
            onPromptChange={setPrompt}
            generating={generating}
            onGenerate={generate}
            composeError={composeError}
            hasDraft={hasDraft}
            subject={subject}
            onSubjectChange={setSubject}
            body={body}
            onBodyChange={setBody}
            drafting={drafting}
            onCreateDraft={createDraft}
            draftError={draftError}
            draftOk={draftOk}
            copied={copied}
            onCopy={copy}
          />
        ) : (
          <TouchTimeline touches={contact.touches} copied={copied} onCopy={copy} />
        )}
      </div>
    </div>
  )
}

function TabButton({
  active,
  onClick,
  icon,
  children,
}: {
  active: boolean
  onClick: () => void
  icon: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors",
        active
          ? "bg-primary/10 text-primary"
          : "text-muted-foreground hover:bg-accent hover:text-foreground",
      )}
    >
      {icon}
      {children}
    </button>
  )
}

function ComposePanel({
  mode,
  onModeChange,
  prompt,
  onPromptChange,
  generating,
  onGenerate,
  composeError,
  hasDraft,
  subject,
  onSubjectChange,
  body,
  onBodyChange,
  drafting,
  onCreateDraft,
  draftError,
  draftOk,
  copied,
  onCopy,
}: {
  mode: OutreachTouchKind
  onModeChange: (m: OutreachTouchKind) => void
  prompt: string
  onPromptChange: (v: string) => void
  generating: boolean
  onGenerate: () => void
  composeError: string | null
  hasDraft: boolean
  subject: string
  onSubjectChange: (v: string) => void
  body: string
  onBodyChange: (v: string) => void
  drafting: boolean
  onCreateDraft: () => void
  draftError: string | null
  draftOk: string | null
  copied: string | null
  onCopy: (key: string, text: string) => void
}) {
  const [templatesOpen, setTemplatesOpen] = useState(true)

  const templates = useMemo(
    () =>
      PROMPT_TEMPLATES.filter(
        (t) => t.applies === mode || t.applies === "both",
      ),
    [mode],
  )

  const applyTemplate = (template: PromptTemplate) => {
    // Toggle off if the same template is already applied verbatim.
    onPromptChange(prompt.trim() === template.prompt ? "" : template.prompt)
  }

  return (
    <div className="flex flex-col">
      <div className="mb-3 inline-flex w-fit rounded-lg border border-border p-0.5">
        <ModeButton active={mode === "initial"} onClick={() => onModeChange("initial")}>
          Initial
        </ModeButton>
        <ModeButton active={mode === "follow_up"} onClick={() => onModeChange("follow_up")}>
          Follow-up
        </ModeButton>
      </div>

      <div className="mb-3 overflow-hidden rounded-lg border border-border bg-background/40">
        <button
          type="button"
          onClick={() => setTemplatesOpen((o) => !o)}
          className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left transition-colors hover:bg-accent/60"
          aria-expanded={templatesOpen}
        >
          <span className="flex items-center gap-1.5 text-xs font-semibold">
            <LayoutTemplate className="size-3.5 text-primary" />
            Prompt templates
            <span className="font-mono text-[10px] font-normal text-muted-foreground">
              {templates.length}
            </span>
          </span>
          <span className="flex items-center gap-1.5 text-[11px] text-muted-foreground">
            {mode === "follow_up" ? "Follow-up" : "Initial"}
            <ChevronDown
              className={cn(
                "size-4 transition-transform",
                templatesOpen ? "" : "-rotate-90",
              )}
            />
          </span>
        </button>

        {templatesOpen ? (
          <div className="border-t border-border p-2">
            <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
              {templates.map((t) => {
                const active = prompt.trim() === t.prompt
                return (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => applyTemplate(t)}
                    aria-pressed={active}
                    className={cn(
                      "flex flex-col gap-0.5 rounded-md border px-2.5 py-2 text-left transition-colors",
                      active
                        ? "border-primary/40 bg-primary/5"
                        : "border-border bg-card hover:border-primary/30 hover:bg-accent",
                    )}
                  >
                    <span className="flex items-center justify-between gap-2 text-xs font-medium">
                      <span className="truncate">{t.title}</span>
                      {active ? (
                        <Check className="size-3 shrink-0 text-primary" />
                      ) : null}
                    </span>
                    <span className="text-[11px] leading-snug text-muted-foreground">
                      {t.description}
                    </span>
                  </button>
                )
              })}
            </div>
            <p className="mt-2 px-0.5 text-[10px] text-muted-foreground">
              Click a template to fill the prompt below, then tweak it before generating.
            </p>
          </div>
        ) : null}
      </div>

      <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
        Your prompt to the LLM (optional)
      </label>
      <textarea
        value={prompt}
        onChange={(e) => onPromptChange(e.target.value)}
        rows={3}
        placeholder={
          mode === "follow_up"
            ? "e.g. Keep it short, mention I applied to the backend role and would love a quick chat."
            : "e.g. Emphasize my AI agent project and interest in their payments infra."
        }
        className={TEXTAREA_CLASS}
      />

      <div className="mt-3">
        <Button size="sm" onClick={onGenerate} disabled={generating}>
          {generating ? (
            <Loader2 className="size-3.5 animate-spin" />
          ) : (
            <Sparkles className="size-3.5" />
          )}
          {hasDraft ? "Regenerate draft" : "Generate draft"}
        </Button>
      </div>

      {composeError ? (
        <p className="mt-3 text-xs text-destructive">{composeError}</p>
      ) : null}

      {hasDraft ? (
        <div className="mt-5 flex flex-col gap-3 border-t border-border pt-5">
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-muted-foreground">Subject</label>
              <button
                type="button"
                onClick={() => onCopy("subject", subject)}
                className="inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
              >
                {copied === "subject" ? (
                  <Check className="size-3" />
                ) : (
                  <Copy className="size-3" />
                )}
                Copy
              </button>
            </div>
            <Input value={subject} onChange={(e) => onSubjectChange(e.target.value)} />
          </div>

          <div className="flex flex-col gap-1.5">
            <label className="text-xs font-medium text-muted-foreground">Email body</label>
            <textarea
              value={body}
              onChange={(e) => onBodyChange(e.target.value)}
              rows={14}
              className={`${TEXTAREA_CLASS} font-mono leading-relaxed`}
            />
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => onCopy("body", body)}
              disabled={!body.trim()}
            >
              {copied === "body" ? (
                <Check className="size-3.5" />
              ) : (
                <Copy className="size-3.5" />
              )}
              {copied === "body" ? "Copied" : "Copy to clipboard"}
            </Button>
            <Button
              size="sm"
              onClick={onCreateDraft}
              disabled={drafting || !subject.trim() || !body.trim()}
            >
              {drafting ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <Mail className="size-3.5" />
              )}
              Create Gmail draft
            </Button>

            {draftOk ? (
              <span className="inline-flex items-center gap-1 text-xs font-medium text-success">
                <Check className="size-3.5" /> Draft created in Gmail
              </span>
            ) : null}
          </div>

          {draftError ? (
            <p className="text-xs text-destructive">{draftError}</p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function ModeButton({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className={`rounded-md px-3 py-1.5 text-xs font-medium transition-colors ${
        active
          ? "bg-primary text-white"
          : "text-muted-foreground hover:text-foreground"
      }`}
    >
      {children}
    </button>
  )
}

function TouchTimeline({
  touches,
  copied,
  onCopy,
}: {
  touches: OutreachTouch[]
  copied: string | null
  onCopy: (key: string, text: string) => void
}) {
  if (touches.length === 0) {
    return (
      <div className="flex flex-col items-center gap-2 rounded-xl border border-dashed border-border bg-background/40 px-5 py-12 text-center text-sm text-muted-foreground">
        <History className="size-5 text-muted-foreground" />
        No emails yet. Switch to Compose to draft the first one.
      </div>
    )
  }

  return (
    <ol className="flex flex-col gap-4">
      {touches.map((t, i) => {
        const followUpNumber = touches
          .slice(0, i + 1)
          .filter((x) => x.kind !== "initial").length
        const label =
          t.kind === "initial" ? "Initial" : `Follow-up #${followUpNumber}`
        const copyKey = `touch-${t.id}`
        return (
          <li key={t.id} className="rounded-lg border border-border bg-background/40 p-4">
            <div className="mb-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[11px] font-medium text-primary">
                  {label}
                </span>
                {t.date ? (
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {t.date}
                  </span>
                ) : null}
                <span className="text-[11px] capitalize text-muted-foreground">
                  {t.status}
                </span>
              </div>
              {t.body ? (
                <button
                  type="button"
                  onClick={() => onCopy(copyKey, t.body)}
                  className="inline-flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground"
                >
                  {copied === copyKey ? (
                    <Check className="size-3" />
                  ) : (
                    <Copy className="size-3" />
                  )}
                  Copy
                </button>
              ) : null}
            </div>

            {t.subject ? (
              <p className="mb-1 text-sm font-medium">{t.subject}</p>
            ) : null}

            {t.prompt ? (
              <p className="mb-2 text-xs italic text-muted-foreground">
                Prompt: {t.prompt}
              </p>
            ) : null}

            {t.body ? (
              <pre className="whitespace-pre-wrap break-words font-sans text-sm leading-relaxed text-foreground/90">
                {t.body}
              </pre>
            ) : (
              <p className="text-xs text-muted-foreground">
                No saved content for this email.
              </p>
            )}
          </li>
        )
      })}
    </ol>
  )
}
