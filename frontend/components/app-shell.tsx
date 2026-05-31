"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import type { ReactNode } from "react"
import {
  LayoutDashboard,
  Briefcase,
  UsersRound,
  Send,
  FileSpreadsheet,
  CalendarClock,
  Settings,
  Zap,
} from "lucide-react"
import { cn } from "@/lib/utils"
import { ThemeToggle } from "@/components/theme-toggle"
import { GlobalEventsProvider } from "@/lib/events-context"

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/jobs", label: "Jobs", icon: Briefcase },
  { href: "/contacts", label: "Contacts", icon: UsersRound },
  { href: "/outreach", label: "Outreach", icon: Send },
  { href: "/csv", label: "CSV Run", icon: FileSpreadsheet },
  { href: "/scraper", label: "Scraper", icon: CalendarClock },
]

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <GlobalEventsProvider>
      <Shell>{children}</Shell>
    </GlobalEventsProvider>
  )
}

function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname()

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
            {NAV.map((item) => {
              const active =
                item.href === "/"
                  ? pathname === "/"
                  : pathname.startsWith(item.href)
              const Icon = item.icon
              return (
                <li key={item.href}>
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

        <SidebarFooter pathname={pathname} />
      </aside>

      <main className="relative z-0 flex min-h-screen w-full flex-col page-transition">
        {children}
      </main>
    </div>
  )
}

function SidebarFooter({ pathname }: { pathname: string }) {
  const settingsActive = pathname.startsWith("/settings")

  return (
    <div className="border-t border-border p-4">
      <Link
        href="/settings"
        className={cn(
          "flex items-center gap-3 rounded-lg px-3 py-2.5 text-[14px] font-medium transition-all duration-200",
          settingsActive
            ? "bg-primary/10 text-primary"
            : "text-muted-foreground hover:bg-accent hover:text-foreground",
        )}
        style={{ transitionTimingFunction: "cubic-bezier(0.16, 1, 0.3, 1)" }}
        aria-current={settingsActive ? "page" : undefined}
      >
        <Settings
          className={cn(
            "size-[18px] magnetic-icon",
            settingsActive ? "text-primary" : "text-muted-foreground",
          )}
          strokeWidth={1.75}
          aria-hidden
        />
        <span>Settings</span>
      </Link>
    </div>
  )
}
