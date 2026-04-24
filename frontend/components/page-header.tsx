import type { ReactNode } from "react"

export function PageHeader({
  title,
  description,
  actions,
  eyebrow,
}: {
  title: string
  description?: string
  actions?: ReactNode
  eyebrow?: ReactNode
}) {
  return (
    <header className="flex flex-col gap-4 border-b border-border bg-card/70 backdrop-blur-xl px-6 py-6 md:flex-row md:items-end md:justify-between md:px-10 md:py-8">
      <div className="min-w-0 stagger-reveal">
        {eyebrow ? (
          <p className="stripe-caption mb-2">
            {eyebrow}
          </p>
        ) : null}
        <h1
          className="text-2xl font-bold text-foreground text-balance md:text-3xl"
          style={{ letterSpacing: '-0.02em', lineHeight: 1.1 }}
        >
          {title}
        </h1>
        {description ? (
          <p className="mt-2 max-w-2xl text-[15px] leading-relaxed text-muted-foreground text-pretty">
            {description}
          </p>
        ) : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2 stagger-reveal" style={{ animationDelay: '60ms' }}>{actions}</div> : null}
    </header>
  )
}
