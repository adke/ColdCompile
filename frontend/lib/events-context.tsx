"use client"

/**
 * Shared global SSE subscription.
 *
 * The AppShell wraps every page with <GlobalEventsProvider>, which opens ONE
 * EventSource against /api/events. Pages consume the latest scheduler state,
 * subscribe to arbitrary event types, and coordinate on things like the
 * cross-page "scraper running" indicator.
 */

import {
  type ReactNode,
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"

import {
  type GlobalEvent,
  type SchedulerStateResp,
  events as eventsApi,
  scheduler,
} from "./api"

type EventHandler = (event: GlobalEvent) => void

interface GlobalEventsContextValue {
  schedulerState: SchedulerStateResp | null
  reloadSchedulerState: () => Promise<SchedulerStateResp | null>
  subscribe: (handler: EventHandler) => () => void
}

const GlobalEventsContext = createContext<GlobalEventsContextValue | null>(null)

export function GlobalEventsProvider({ children }: { children: ReactNode }) {
  const [schedulerState, setSchedulerState] = useState<SchedulerStateResp | null>(null)
  const handlersRef = useRef<Set<EventHandler>>(new Set())

  const reloadSchedulerState = useCallback(async () => {
    try {
      const state = await scheduler.state()
      setSchedulerState(state)
      return state
    } catch (err) {
      console.warn("[events] failed to fetch scheduler state", err)
      return null
    }
  }, [])

  useEffect(() => {
    void reloadSchedulerState()
    const unsubscribe = eventsApi.subscribeGlobal((event) => {
      if (event.type === "scheduler_heartbeat") {
        setSchedulerState({
          running: event.running,
          secondsUntilNextRun: event.secondsUntilNextRun ?? null,
          lastCycleAt: event.lastCycleAt,
          lastCycle: event.lastCycle,
          currentCycle: event.currentCycle,
        })
      } else if (event.type === "cycle_complete") {
        setSchedulerState((prev) =>
          prev
            ? {
                ...prev,
                lastCycle: event.stats,
                lastCycleAt: new Date().toISOString(),
              }
            : prev,
        )
      }
      handlersRef.current.forEach((h) => h(event))
    })
    return unsubscribe
  }, [reloadSchedulerState])

  const subscribe = useCallback((handler: EventHandler) => {
    handlersRef.current.add(handler)
    return () => {
      handlersRef.current.delete(handler)
    }
  }, [])

  const value = useMemo(
    () => ({ schedulerState, reloadSchedulerState, subscribe }),
    [schedulerState, reloadSchedulerState, subscribe],
  )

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
      schedulerState: null,
      reloadSchedulerState: async () => null,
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
