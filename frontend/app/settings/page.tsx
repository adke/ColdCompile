"use client"

import { useCallback, useEffect, useState, type ChangeEvent } from "react"
import {
  Check,
  Cpu,
  ExternalLink,
  Eye,
  EyeOff,
  FileText,
  Key,
  Mail,
  Upload,
} from "lucide-react"

import { AppShell } from "@/components/app-shell"
import { PageHeader } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { ApiError, type SettingsResp, settings as settingsApi } from "@/lib/api"

type KeyName = "tavily" | "hunter" | "serper" | "myemailverifier" | "openrouter"

const API_KEYS: {
  name: KeyName
  label: string
  help: string
  link: string
  envName: string
}[] = [
  {
    name: "tavily",
    label: "Tavily",
    help: "Web research — company context + domain fallback.",
    link: "https://tavily.com",
    envName: "TAVILY_API_KEY",
  },
  {
    name: "hunter",
    label: "Hunter.io",
    help: "Primary contact discovery (domain + department search).",
    link: "https://hunter.io",
    envName: "HUNTER_API_KEY",
  },
  {
    name: "serper",
    label: "Serper",
    help: "Google search fallback for public email extraction.",
    link: "https://serper.dev",
    envName: "SERPER_API_KEY",
  },
  {
    name: "myemailverifier",
    label: "MyEmailVerifier",
    help: "Validates non-Hunter emails before drafting.",
    link: "https://myemailverifier.com",
    envName: "MYEMAILVERIFIER_API_KEY",
  },
  {
    name: "openrouter",
    label: "OpenRouter",
    help: "Cold-email drafting LLM (defaults to google/gemma-4-31b-it).",
    link: "https://openrouter.ai",
    envName: "OPENROUTER_API_KEY",
  },
]

export default function SettingsPage() {
  return (
    <AppShell>
      <SettingsBody />
    </AppShell>
  )
}

function SettingsBody() {
  const [state, setState] = useState<SettingsResp | null>(null)
  const [loading, setLoading] = useState(true)
  const [keyDrafts, setKeyDrafts] = useState<Record<string, string>>({})
  const [reveal, setReveal] = useState<Record<string, boolean>>({})
  const [ollamaDraft, setOllamaDraft] = useState("")
  const [openrouterDraft, setOpenrouterDraft] = useState("")
  const [savingModels, setSavingModels] = useState(false)
  const [uploadingResume, setUploadingResume] = useState(false)
  const [uploadingCreds, setUploadingCreds] = useState(false)
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null)

  const hydrate = useCallback((resp: SettingsResp) => {
    setState(resp)
    setOllamaDraft(resp.models.ollama ?? "")
    setOpenrouterDraft(resp.models.openrouter_email ?? "")
  }, [])

  const load = useCallback(async () => {
    setLoading(true)
    try {
      hydrate(await settingsApi.get())
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof Error ? err.message : "Failed to load settings",
      })
    } finally {
      setLoading(false)
    }
  }, [hydrate])

  useEffect(() => {
    void load()
  }, [load])

  const saveKey = useCallback(
    async (name: KeyName) => {
      const value = keyDrafts[name]
      if (!value) return
      try {
        const resp = await settingsApi.saveKeys({ [name]: value })
        hydrate(resp)
        setKeyDrafts((prev) => ({ ...prev, [name]: "" }))
        setNotice({ kind: "ok", text: `Saved ${name}.` })
      } catch (err) {
        setNotice({
          kind: "error",
          text: err instanceof ApiError ? err.message : `Failed to save ${name}`,
        })
      }
    },
    [keyDrafts, hydrate],
  )

  const saveModels = useCallback(async () => {
    setSavingModels(true)
    try {
      const resp = await settingsApi.saveModels({
        ollama: ollamaDraft,
        openrouter_email: openrouterDraft,
      })
      hydrate(resp)
      setNotice({ kind: "ok", text: "Model settings saved." })
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Failed to save models",
      })
    } finally {
      setSavingModels(false)
    }
  }, [ollamaDraft, openrouterDraft, hydrate])

  const uploadResume = useCallback(
    async (e: ChangeEvent<HTMLInputElement>) => {
      const f = e.target.files?.[0]
      if (!f) return
      setUploadingResume(true)
      try {
        const resp = await settingsApi.uploadResume(f)
        hydrate(resp)
        setNotice({ kind: "ok", text: `Uploaded ${f.name}.` })
      } catch (err) {
        setNotice({
          kind: "error",
          text: err instanceof ApiError ? err.message : "Resume upload failed",
        })
      } finally {
        setUploadingResume(false)
        e.target.value = ""
      }
    },
    [hydrate],
  )

  const uploadCreds = useCallback(
    async (e: ChangeEvent<HTMLInputElement>) => {
      const f = e.target.files?.[0]
      if (!f) return
      setUploadingCreds(true)
      try {
        const resp = await settingsApi.uploadGmailCredentials(f)
        hydrate(resp)
        setNotice({ kind: "ok", text: "Gmail credentials uploaded." })
      } catch (err) {
        setNotice({
          kind: "error",
          text: err instanceof ApiError ? err.message : "Credentials upload failed",
        })
      } finally {
        setUploadingCreds(false)
        e.target.value = ""
      }
    },
    [hydrate],
  )

  const disconnectGmail = useCallback(async () => {
    try {
      const resp = await settingsApi.disconnectGmail()
      hydrate(resp)
      setNotice({ kind: "ok", text: "Gmail disconnected. Token cleared." })
    } catch (err) {
      setNotice({
        kind: "error",
        text: err instanceof ApiError ? err.message : "Failed to disconnect",
      })
    }
  }, [hydrate])

  if (loading || !state) {
    return (
      <div className="flex h-[60vh] w-full items-center justify-center">
        <p className="text-sm text-muted-foreground">Loading settings…</p>
      </div>
    )
  }

  const gmail = state.gmail
  const resume = state.resume

  return (
    <>
      <PageHeader
        eyebrow="Configuration"
        title="Settings"
        description="API keys, resume, and Gmail OAuth. Edits are persisted to backend/data/settings.json and re-applied to the running process immediately."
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

        <section className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="flex items-center gap-2 border-b border-border px-5 py-4">
            <Key className="size-4 text-muted-foreground" />
            <h2 className="text-sm font-semibold tracking-tight">API keys</h2>
          </div>
          <ul className="divide-y divide-border">
            {API_KEYS.map((k) => {
              const current = state.api_keys[k.name]
              const filled = Boolean(current?.present)
              const draft = keyDrafts[k.name] ?? ""
              const revealed = reveal[k.name]
              return (
                <li
                  key={k.name}
                  className="grid items-center gap-4 px-5 py-4 md:grid-cols-[1fr_2fr_auto]"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <p className="text-sm font-medium">{k.label}</p>
                      {filled ? (
                        <span className="inline-flex items-center gap-1 rounded-md border border-success/30 bg-success/10 px-1.5 py-0.5 font-mono text-[10px] text-success">
                          <Check className="size-3" /> {current?.last4 ? `...${current.last4}` : "set"}
                        </span>
                      ) : (
                        <span className="rounded-md border border-destructive/30 bg-destructive/10 px-1.5 py-0.5 font-mono text-[10px] text-destructive">
                          missing
                        </span>
                      )}
                    </div>
                    <p className="mt-0.5 text-xs text-muted-foreground">{k.help}</p>
                    <a
                      href={k.link}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 inline-flex items-center gap-1 font-mono text-[11px] text-muted-foreground hover:text-foreground"
                    >
                      {k.link.replace("https://", "")}
                      <ExternalLink className="size-2.5" />
                    </a>
                  </div>

                  <div className="min-w-0">
                    <Label className="sr-only" htmlFor={k.name}>
                      {k.label}
                    </Label>
                    <div className="relative">
                      <Input
                        id={k.name}
                        type={revealed ? "text" : "password"}
                        value={draft}
                        onChange={(e) =>
                          setKeyDrafts((prev) => ({ ...prev, [k.name]: e.target.value }))
                        }
                        placeholder={filled ? `${k.envName} saved` : `${k.envName}=…`}
                        className="pr-9 font-mono text-xs"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setReveal((r) => ({ ...r, [k.name]: !r[k.name] }))
                        }
                        className="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground transition-colors hover:text-foreground"
                        aria-label={revealed ? "Hide key" : "Show key"}
                      >
                        {revealed ? (
                          <EyeOff className="size-3.5" />
                        ) : (
                          <Eye className="size-3.5" />
                        )}
                      </button>
                    </div>
                  </div>

                  <Button
                    variant="outline"
                    size="sm"
                    className="justify-self-end"
                    onClick={() => saveKey(k.name)}
                    disabled={!draft}
                  >
                    Save
                  </Button>
                </li>
              )
            })}
          </ul>
        </section>

        <section className="overflow-hidden rounded-xl border border-border bg-card">
          <div className="flex items-center justify-between gap-2 border-b border-border px-5 py-4">
            <div className="flex items-center gap-2">
              <Cpu className="size-4 text-muted-foreground" />
              <h2 className="text-sm font-semibold tracking-tight">Models</h2>
            </div>
            <Button size="sm" onClick={saveModels} disabled={savingModels}>
              {savingModels ? "Saving" : "Save models"}
            </Button>
          </div>
          <div className="grid gap-5 p-5 md:grid-cols-2">
            <div>
              <Label className="text-xs font-medium">Local Ollama model</Label>
              <Input
                className="mt-1.5 font-mono text-xs"
                value={ollamaDraft}
                onChange={(e) => setOllamaDraft(e.target.value)}
              />
              <p className="mt-1 text-[11px] text-muted-foreground">
                Used by <code className="font-mono">classify</code>,{" "}
                <code className="font-mono">resume</code>, and Serper pair-matching. Requires a local Ollama server on :11434.
              </p>
            </div>
            <div>
              <Label className="text-xs font-medium">OpenRouter email model</Label>
              <Input
                className="mt-1.5 font-mono text-xs"
                value={openrouterDraft}
                onChange={(e) => setOpenrouterDraft(e.target.value)}
              />
              <p className="mt-1 text-[11px] text-muted-foreground">
                Drafts the final cold email in the <code className="font-mono">write</code> node.
              </p>
            </div>
          </div>
        </section>

        <div className="grid gap-6 md:grid-cols-2">
          <section className="overflow-hidden rounded-xl border border-border bg-card">
            <div className="flex items-center gap-2 border-b border-border px-5 py-4">
              <FileText className="size-4 text-muted-foreground" />
              <h2 className="text-sm font-semibold tracking-tight">Resume</h2>
            </div>
            <div className="flex flex-col gap-4 p-5">
              <div className="flex items-center justify-between rounded-md border border-border bg-background/40 px-3 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-sm">
                    {resume.filename || "resume.pdf"}
                  </p>
                  <p className="font-mono text-[11px] text-muted-foreground">
                    {resume.exists
                      ? `PDF · ${formatBytes(resume.size_bytes)}`
                      : "no PDF uploaded"}
                  </p>
                </div>
                <span
                  className={
                    "rounded-md border px-1.5 py-0.5 font-mono text-[10px] " +
                    (resume.exists
                      ? "border-success/30 bg-success/10 text-success"
                      : "border-destructive/30 bg-destructive/10 text-destructive")
                  }
                >
                  {resume.exists ? "active" : "missing"}
                </span>
              </div>

              <label
                htmlFor="resume-upload"
                className="group flex cursor-pointer items-center justify-center gap-2 rounded-md border border-dashed border-border bg-background/40 px-4 py-6 text-xs text-muted-foreground transition-colors hover:border-primary/50 hover:text-foreground"
              >
                <Upload className="size-3.5" />
                {uploadingResume ? "Uploading…" : "Replace resume (PDF)"}
                <input
                  id="resume-upload"
                  type="file"
                  accept="application/pdf"
                  className="sr-only"
                  onChange={uploadResume}
                />
              </label>

              <p className="text-[11px] text-muted-foreground">
                The first 8,000 characters are passed to the{" "}
                <code className="font-mono">resume</code> node as grounding context.
              </p>
            </div>
          </section>

          <section className="overflow-hidden rounded-xl border border-border bg-card">
            <div className="flex items-center gap-2 border-b border-border px-5 py-4">
              <Mail className="size-4 text-muted-foreground" />
              <h2 className="text-sm font-semibold tracking-tight">Gmail</h2>
            </div>
            <div className="flex flex-col gap-4 p-5">
              <div className="flex items-center justify-between rounded-md border border-border bg-background/40 px-3 py-2.5">
                <div>
                  <p className="text-sm">
                    {gmail.connected
                      ? "Authorized (token.json present)"
                      : gmail.credentials_uploaded
                        ? "credentials.json uploaded"
                        : "Not connected"}
                  </p>
                  <p className="font-mono text-[11px] text-muted-foreground">
                    scope · gmail.compose
                  </p>
                </div>
                {gmail.connected ? (
                  <span className="inline-flex items-center gap-1 rounded-md border border-success/30 bg-success/10 px-1.5 py-0.5 font-mono text-[10px] text-success">
                    <Check className="size-3" /> connected
                  </span>
                ) : (
                  <span className="rounded-md border border-destructive/30 bg-destructive/10 px-1.5 py-0.5 font-mono text-[10px] text-destructive">
                    {gmail.credentials_uploaded ? "needs auth" : "no credentials"}
                  </span>
                )}
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <label
                  htmlFor="gmail-credentials"
                  className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:bg-accent"
                >
                  <Upload className="size-3.5" />
                  {uploadingCreds ? "Uploading…" : "Upload credentials.json"}
                  <input
                    id="gmail-credentials"
                    type="file"
                    accept="application/json,.json"
                    className="sr-only"
                    onChange={uploadCreds}
                  />
                </label>

                {gmail.connected ? (
                  <Button size="sm" variant="outline" onClick={disconnectGmail}>
                    Disconnect
                  </Button>
                ) : null}
              </div>

              <p className="text-[11px] text-muted-foreground">
                First-time auth runs locally: after uploading credentials.json, run the
                pipeline once from the server host to complete the OAuth handshake. The
                token is cached in <code className="font-mono">backend/token.json</code>.
              </p>
            </div>
          </section>
        </div>
      </div>
    </>
  )
}

function formatBytes(bytes: number): string {
  if (!bytes) return "0 B"
  const units = ["B", "KB", "MB", "GB"]
  let n = bytes
  let i = 0
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024
    i += 1
  }
  return `${n.toFixed(n < 10 && i > 0 ? 1 : 0)} ${units[i]}`
}
