"use client"

import { useCallback, useEffect, useMemo, useState } from "react"
import {
  Check,
  Copy,
  Loader2,
  Mail,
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
import { ApiError, outreach as outreachApi } from "@/lib/api"
import { useGlobalEventListener } from "@/lib/events-context"
import type { OutreachContact, OutreachTouch, OutreachTouchKind } from "@/lib/types"

const TEXTAREA_CLASS =
  "w-full min-h-[1rem] rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-xs outline-none transition-[color,box-shadow] placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-ring/50 focus-visible:ring-[3px] disabled:cursor-not-allowed disabled:opacity-50"

const contactKey = (c: { company: string; email: string }) =>
  `${c.company}|${c.email}`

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
  const [selectedKey, setSelectedKey] = useState<string | null>(null)
  const [showAdd, setShowAdd] = useState(false)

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

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return contacts
    return contacts.filter(
      (c) =>
        c.company.toLowerCase().includes(q) ||
        c.name.toLowerCase().includes(q) ||
        c.email.toLowerCase().includes(q) ||
        c.position.toLowerCase().includes(q),
    )
  }, [contacts, query])

  const selected = useMemo(
    () => contacts.find((c) => contactKey(c) === selectedKey) ?? null,
    [contacts, selectedKey],
  )

  const handleAdded = useCallback(
    (contact: OutreachContact) => {
      setShowAdd(false)
      setSelectedKey(contactKey(contact))
      void load()
    },
    [load],
  )

  return (
    <>
      <PageHeader
        eyebrow="Smart outreach"
        title="Outreach"
        description={`Manage everyone you have contacted, review past emails, and draft initial or follow-up messages with the LLM. ${contacts.length} contact${contacts.length === 1 ? "" : "s"} tracked.`}
        actions={
          <>
            <Button variant="outline" size="sm" onClick={load} disabled={loading}>
              <RefreshCw className={`size-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </Button>
            <Button size="sm" onClick={() => setShowAdd((v) => !v)}>
              <Plus className="size-3.5" /> Add contact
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

        {showAdd ? (
          <AddContactForm
            onCancel={() => setShowAdd(false)}
            onAdded={handleAdded}
          />
        ) : null}

        <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
          <ContactList
            contacts={filtered}
            loading={loading}
            total={contacts.length}
            query={query}
            onQueryChange={setQuery}
            selectedKey={selectedKey}
            onSelect={(c) => setSelectedKey(contactKey(c))}
          />

          {selected ? (
            <ContactDetail
              key={contactKey(selected)}
              contact={selected}
              onTouchSaved={load}
            />
          ) : (
            <div className="flex min-h-[20rem] items-center justify-center rounded-xl border border-dashed border-border bg-card text-sm text-muted-foreground">
              Select a contact to view their history and compose an email.
            </div>
          )}
        </div>
      </div>
    </>
  )
}

function ContactList({
  contacts,
  loading,
  total,
  query,
  onQueryChange,
  selectedKey,
  onSelect,
}: {
  contacts: OutreachContact[]
  loading: boolean
  total: number
  query: string
  onQueryChange: (q: string) => void
  selectedKey: string | null
  onSelect: (c: OutreachContact) => void
}) {
  return (
    <div className="flex flex-col gap-3">
      <div className="relative">
        <Search className="absolute left-2 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" />
        <Input
          value={query}
          onChange={(e) => onQueryChange(e.target.value)}
          placeholder="Search contacts, companies, emails…"
          className="h-9 w-full pl-7 text-sm"
        />
      </div>

      <div className="flex flex-col gap-2">
        {contacts.map((c) => {
          const active = contactKey(c) === selectedKey
          return (
            <button
              key={contactKey(c)}
              type="button"
              onClick={() => onSelect(c)}
              className={`flex flex-col gap-1 rounded-xl border px-4 py-3 text-left transition-colors ${
                active
                  ? "border-primary/40 bg-primary/5"
                  : "border-border bg-card hover:bg-accent"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="truncate text-sm font-semibold">
                  {c.name || c.email || "Unknown"}
                </span>
                <TouchCountBadge count={c.touch_count} />
              </div>
              <span className="truncate text-xs text-muted-foreground">
                {c.company}
                {c.position ? ` · ${c.position}` : ""}
              </span>
              <div className="flex items-center justify-between gap-2">
                <span className="truncate font-mono text-[11px] text-muted-foreground">
                  {c.email || "—"}
                </span>
                {c.last_contacted ? (
                  <span className="shrink-0 font-mono text-[11px] text-muted-foreground">
                    {c.last_contacted}
                  </span>
                ) : null}
              </div>
            </button>
          )
        })}

        {contacts.length === 0 && !loading ? (
          <div className="rounded-xl border border-dashed border-border bg-card py-12 text-center text-sm text-muted-foreground">
            {total === 0
              ? "No contacts yet. Add one or run a scrape/CSV batch."
              : "No contacts match your search."}
          </div>
        ) : null}
      </div>
    </div>
  )
}

function TouchCountBadge({ count }: { count: number }) {
  return (
    <span className="shrink-0 rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
      {count} touch{count === 1 ? "" : "es"}
    </span>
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
    <div className="rounded-xl border border-border bg-card p-5">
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

      {error ? (
        <p className="mt-3 text-xs text-destructive">{error}</p>
      ) : null}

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
  onTouchSaved,
}: {
  contact: OutreachContact
  onTouchSaved: () => Promise<void> | void
}) {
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
    <div className="flex flex-col gap-5">
      <div className="rounded-xl border border-border bg-card p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="truncate text-base font-semibold">
              {contact.name || contact.email || "Unknown"}
            </h2>
            <p className="truncate text-sm text-muted-foreground">
              {contact.position ? `${contact.position} · ` : ""}
              {contact.company}
            </p>
            <p className="mt-1 truncate font-mono text-xs text-muted-foreground">
              {contact.email || "no email on file"}
            </p>
          </div>
          <span className="shrink-0 rounded-full bg-muted px-2.5 py-1 text-[11px] font-medium text-muted-foreground capitalize">
            via {contact.source || "unknown"}
          </span>
        </div>
      </div>

      <TouchTimeline
        touches={contact.touches}
        copied={copied}
        onCopy={copy}
      />

      <div className="rounded-xl border border-border bg-card p-5">
        <h3 className="mb-3 text-sm font-semibold">Compose email</h3>

        <div className="mb-3 inline-flex rounded-lg border border-border p-0.5">
          <ModeButton active={mode === "initial"} onClick={() => setMode("initial")}>
            Initial
          </ModeButton>
          <ModeButton active={mode === "follow_up"} onClick={() => setMode("follow_up")}>
            Follow-up
          </ModeButton>
        </div>

        <label className="mb-1.5 block text-xs font-medium text-muted-foreground">
          Your prompt to the LLM (optional)
        </label>
        <textarea
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          rows={3}
          placeholder={
            mode === "follow_up"
              ? "e.g. Keep it short, mention I applied to the backend role and would love a quick chat."
              : "e.g. Emphasize my AI agent project and interest in their payments infra."
          }
          className={TEXTAREA_CLASS}
        />

        <div className="mt-3">
          <Button size="sm" onClick={generate} disabled={generating}>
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
                  onClick={() => copy("subject", subject)}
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
              <Input value={subject} onChange={(e) => setSubject(e.target.value)} />
            </div>

            <div className="flex flex-col gap-1.5">
              <label className="text-xs font-medium text-muted-foreground">Email body</label>
              <textarea
                value={body}
                onChange={(e) => setBody(e.target.value)}
                rows={14}
                className={`${TEXTAREA_CLASS} font-mono leading-relaxed`}
              />
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => copy("body", body)}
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
                onClick={createDraft}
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
      <div className="rounded-xl border border-dashed border-border bg-card px-5 py-8 text-center text-sm text-muted-foreground">
        No emails yet. Compose the first one below.
      </div>
    )
  }

  let followUpCount = 0
  return (
    <div className="rounded-xl border border-border bg-card p-5">
      <h3 className="mb-4 text-sm font-semibold">
        History ({touches.length} touch{touches.length === 1 ? "" : "es"})
      </h3>
      <ol className="flex flex-col gap-4">
        {touches.map((t) => {
          const label =
            t.kind === "initial"
              ? "Initial"
              : `Follow-up #${(followUpCount += 1)}`
          const copyKey = `touch-${t.id}`
          return (
            <li
              key={t.id}
              className="rounded-lg border border-border bg-background/40 p-4"
            >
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
    </div>
  )
}
