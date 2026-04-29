"use client"

/**
 * Shared global SSE subscription.
 *
 * The AppShell wraps every page with <GlobalEventsProvider>, which opens ONE
 * EventSource against /api/events. Pages subscribe to arbitrary event types and
 * coordinate on cycle, job, pipeline, and CSV updates.
 */

import {
  type ReactNode,
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
} from "react"

import { type GlobalEvent, events as eventsApi } from "./api"

type EventHandler = (event: GlobalEvent) => void

interface GlobalEventsContextValue {
  subscribe: (handler: EventHandler) => () => void
}

const GlobalEventsContext = createContext<GlobalEventsContextValue | null>(null)

export function GlobalEventsProvider({ children }: { children: ReactNode }) {
  const handlersRef = useRef<Set<EventHandler>>(new Set())

  useEffect(() => {
    const unsubscribe = eventsApi.subscribeGlobal((event) => {
      handlersRef.current.forEach((h) => h(event))
    })
    return unsubscribe
  }, [])

  const subscribe = useCallback((handler: EventHandler) => {
    handlersRef.current.add(handler)
    return () => {
      handlersRef.current.delete(handler)
    }
  }, [])

  const value = useMemo(() => ({ subscribe }), [subscribe])

  return (
    <GlobalEventsContext.Provider value={value}>
      {children}
    </GlobalEventsContext.Provider>
  )
}

export function useGlobalEvents(): GlobalEventsContextValue {
  const ctx = useContext(GlobalEventsContext)
  if (!ctx) {
    return {
      subscribe: () => () => {},
    }
  }
  return ctx
}

export function useGlobalEventListener(
  handler: EventHandler,
  dependencies: ReadonlyArray<unknown> = [],
): void {
  const { subscribe } = useGlobalEvents()
  useEffect(() => {
    return subscribe(handler)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subscribe, ...dependencies])
}
