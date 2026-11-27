import { useEffect, useRef } from 'react'

// In-app back navigation. The browser's Back (a phone's back button, a desktop's back arrow, a swipe) walks the
// app's own pages instead of leaving it:
//   * every page change the person makes is one history entry;
//   * every open sheet or full-screen editor is one history entry on top, so Back closes it first;
//   * under the first page sits a "guard" entry: reaching it asks "Leave urPost?" instead of leaving.
// This module is the only place that touches `history` and `popstate`.

export type Route = { tab: string; open: unknown }
type St = { guard?: 1; app?: 1; tab?: string; open?: unknown; layer?: number }
export type RouteEvent = { guard: true } | { route: Route }

type Layer = { id: number; back: () => void; pushed: boolean }
const layers: Layer[] = []
let nextId = 1
let pending = 0                 // history.back() calls we made ourselves; their popstate is not a person's Back
let pendingTimer = 0
const idle: (() => void)[] = [] // history changes that wait until our own backs have landed
let routeCb: ((e: RouteEvent) => void) | null = null
let dirty = 0

const flush = () => { idle.splice(0).forEach((f) => f()) }
const whenIdle = (fn: () => void) => { if (pending) idle.push(fn); else fn() }
function ownBack() {
  pending++
  window.clearTimeout(pendingTimer)
  pendingTimer = window.setTimeout(() => { pending = 0; flush() }, 600)  // a back that went nowhere must not block forever
  window.history.back()
}

function onPop(e: PopStateEvent) {
  if (pending > 0) {
    pending--
    if (!pending) { window.clearTimeout(pendingTimer); flush() }
    return
  }
  const st = e.state as St | null
  const top = [...layers].reverse().find((l) => l.pushed)
  if (top) {
    if (st?.layer === top.id) return
    window.history.pushState({ layer: top.id }, '')  // keep its place; if it closes, its cleanup steps back off this entry
    top.back()
    return
  }
  if (st?.layer) { window.history.back(); return }   // an entry left behind by a sheet that closed another way
  if (st?.guard) routeCb?.({ guard: true })
  else if (st?.app) routeCb?.({ route: { tab: st.tab ?? 'today', open: st.open ?? null } })
}
if (typeof window !== 'undefined') window.addEventListener('popstate', onPop)

/** Sets up the guard and first page on a fresh load; after a reload it just returns the page the entry holds. */
export function initHistory(wanted: Route): Route {
  const st = window.history.state as St | null
  if (st?.app) return { tab: st.tab ?? 'today', open: st.open ?? null }
  const home: Route = { tab: 'today', open: null }
  if (!st?.guard) window.history.replaceState({ guard: 1 } satisfies St, '')
  window.history.pushState({ app: 1, ...home } satisfies St, '')
  if (wanted.tab !== 'today') window.history.pushState({ app: 1, ...wanted } satisfies St, '')  // Back from here reaches Home first
  return wanted.tab !== 'today' ? wanted : home
}

export const pushRoute = (r: Route) => whenIdle(() => window.history.pushState({ app: 1, ...r } satisfies St, ''))
export const replaceRoute = (r: Route) => whenIdle(() => (window.history.state as St | null)?.app && window.history.replaceState({ app: 1, ...r } satisfies St, ''))
export function onRoute(cb: (e: RouteEvent) => void) { routeCb = cb; return () => { if (routeCb === cb) routeCb = null } }
/** Step back off the current entry without treating it as a person's Back. */
export const back = () => window.history.back()

/** While `active`, the browser's Back calls `onBack` first (close a sheet, ask before discarding) instead of leaving the page. */
export function useBackLayer(active: boolean, onBack: () => void) {
  const ref = useRef(onBack)
  ref.current = onBack
  useEffect(() => {
    if (!active) return
    const layer: Layer = { id: nextId++, back: () => ref.current(), pushed: false }
    layers.push(layer)
    whenIdle(() => {
      if (layers.includes(layer) && !layer.pushed) { window.history.pushState({ layer: layer.id } satisfies St, ''); layer.pushed = true }
    })
    return () => {
      const i = layers.indexOf(layer)
      if (i < 0) return
      layers.splice(i, 1)
      if (layer.pushed && (window.history.state as St | null)?.layer === layer.id) ownBack()
    }
  }, [active])
}

/** Marks unsaved work: the browser asks before the tab closes or reloads, and Back asks before leaving the page. */
export function useUnsaved(active: boolean) {
  useEffect(() => {
    if (!active) return
    dirty++
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => { dirty--; window.removeEventListener('beforeunload', warn) }
  }, [active])
}
export const hasUnsaved = () => dirty > 0
