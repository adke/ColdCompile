"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import {
  LayoutDashboard,
  Briefcase,
  UsersRound,
  FileSpreadsheet,
  CalendarClock,
  Settings,
  Github,
  Zap,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { Countdown } from "@/components/countdown"
import { ThemeToggle } from "@/components/theme-toggle"
import { GlobalEventsProvider, useGlobalEvents } from "@/lib/events-context"

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/jobs", label: "Jobs", icon: Briefcase },
  { href: "/contacts", label: "Contacts", icon: UsersRound },
  { href: "/csv", label: "CSV Run", icon: FileSpreadsheet },
  { href: "/scheduler", label: "Scheduler", icon: CalendarClock },
  { href: "/settings", label: "Settings", icon: Settings },
]

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <GlobalEventsProvider>
      <Shell>{children}</Shell>
    </GlobalEventsProvider>
  )
}

function Shell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const { schedulerState } = useGlobalEvents()
  const running = Boolean(schedulerState?.running)
  const seconds = schedulerState?.secondsUntilNextRun ?? null

  return (
    <div className="flex min-h-screen">
      <div className="aurora-bg" aria-hidden="true" />

      <aside
        className="sticky top-0 z-10 hidden h-screen w-60 shrink-0 flex-col border-r border-border bg-card/80 backdrop-blur-xl md:flex"
        aria-label="Primary"
      >
        <div className="flex h-16 items-center justify-between border-b border-border px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex size-9 items-center justify-center rounded-lg bg-primary shadow-sm">
              <Zap className="size-5 text-white" strokeWidth={2} />
            </div>
            <span
              className="text-[15px] font-semibold text-foreground"
              style={{ letterSpacing: "-0.02em" }}
            >
              ColdCompile
            </span>
          </div>
          <ThemeToggle />
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4">
          <ul className="flex flex-col gap-1">
            {NAV.map((item, index) => {
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname.startsWith(item.href)
              const Icon = item.icon
              return (
                <li
                  key={item.href}
                  className="stagger-reveal"
                  style={{ animationDelay: `${index * 20}ms` }}
                >
                  <Link
                    href={item.href}
                    className={cn(
                      "group flex items-center gap-3 rounded-lg px-3 py-2.5 text-[14px] font-medium transition-all duration-200",
                      active
                        ? "bg-primary/10 text-primary"
                        : "text-muted-foreground hover:bg-accent hover:text-foreground",
                    )}
                    style={{ transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)" }}
                    aria-current={active ? "page" : undefined}
                  >
                    <Icon
                      className={cn(
                        "size-[18px] magnetic-icon",
                        active
                          ? "text-primary"
                          : "text-muted-foreground group-hover:text-foreground",
                      )}
                      strokeWidth={1.75}
                      aria-hidden
                    />
                    <span>{item.label}</span>
                  </Link>
                </li>
              )
            })}
          </ul>
        </nav>

        <div className="border-t border-border p-4">
          <div className="rounded-lg bg-accent p-3.5">
            <div
              className="flex items-center gap-2 text-xs font-semibold text-foreground"
              style={{ letterSpacing: "-0.01em" }}
            >
              <span className="relative flex size-2">
                <span
                  className={cn(
                    "absolute inline-flex size-full rounded-full",
                    running
                      ? "animate-pulse-glow bg-primary"
                      : "bg-muted-foreground/40",
                  )}
                />
                <span
                  className={cn(
                    "relative inline-flex size-2 rounded-full",
                    running ? "bg-primary" : "bg-muted-foreground/60",
                  )}
                />
              </span>
              <span>{running ? "Scraper active" : "Scraper paused"}</span>
            </div>
            <p className="mt-2 text-[13px] text-muted-foreground">
              {running ? (
                seconds === null || seconds === undefined ? (
                  <span>scheduling…</span>
                ) : (
                  <>
                    Next run in{" "}
                    <Countdown
                      secondsRemaining={seconds}
                      className="font-mono font-medium text-primary"
                      paused={!running}
                    />
                  </>
                )
              ) : (
                <span>Tap Scheduler to resume.</span>
              )}
            </p>
          </div>

          <a
            href="https://github.com/"
            target="_blank"
            rel="noreferrer"
            className="mt-3 flex items-center justify-between rounded-lg px-2 py-2 text-xs text-muted-foreground transition-all hover:bg-accent hover:text-foreground"
            style={{ transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)" }}
          >
            <span className="flex items-center gap-2">
              <Github className="size-4 magnetic-icon" strokeWidth={1.5} /> ColdCompile
            </span>
            <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-[10px]">
              main
            </span>
          </a>
        </div>
      </aside>

      <main className="relative z-0 flex min-h-screen w-full flex-col page-transition">
        {children}
      </main>
    </div>
  )
}
