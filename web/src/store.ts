import { createContext, useContext } from 'react'
import type { Channel, Content, Entry, Me } from './api'

export type Tab = 'today' | 'create' | 'insights' | 'practice' | 'week' | 'teaching' | 'services' | 'calendar' | 'content' | 'library' | 'settings' | 'channels' | 'addons' | 'people' | 'brand' | 'streambox' | 'live' | 'pictures' | 'askai' | 'alerts' | 'appearance' | 'bin' | 'cutover' | 'backups' | 'account' | 'church' | 'cinematic' | 'program' | 'blackouts' | 'shares' | 'limits' | 'storage' | 'service' | 'presets' | 'ai' | 'health' | 'pilot'

export type Open = { rev?: number; content?: number; entry?: number; schedule?: boolean | number; view?: 'upcoming' | 'past' | 'month' | 'schedules'; review?: boolean; waiting?: boolean; makePosts?: number; studio?: 'thumbnails' | 'files' | 'templates' | 'brand' | 'voice'; svc?: SvcPage; sub?: string }

/** The five tabs of one service's page, in the order the week happens. */
export type SvcPage = 'overview' | 'airs' | 'words' | 'golive' | 'after'

/** What every screen shares: who is signed in and the working set (content, calendar, channels). */
export interface Store {
  me: Me
  content: Content[]
  entries: Entry[]
  channels: Channel[]
  ready: boolean
  refresh: () => Promise<void>
  /** Reads who is signed in again, after something about the church or the person changed. */
  reloadMe: () => Promise<void>
  go: (tab: Tab, open?: Open) => void
  open: Open | null
  clearOpen: () => void
}

export const StoreCtx = createContext<Store | null>(null)
export const useStore = () => {
  const s = useContext(StoreCtx)
  if (!s) throw new Error('store missing')
  return s
}

export type Stage = 'needs' | 'edited' | 'approved' | 'scheduled' | 'publishing' | 'sent' | 'partial' | 'held' | 'failed' | 'verify'
export const STAGE_LABEL: Record<Stage, string> = {
  needs: 'Needs approval', edited: 'Edited, needs approval', approved: 'Approved', scheduled: 'Scheduled', publishing: 'Sending',
  sent: 'Sent', partial: 'Partly sent', held: 'Held', failed: 'Failed', verify: 'Check delivery',
}
export const STAGE_TONE: Record<Stage, 'warn' | 'ok' | 'gold' | 'bad'> = {
  needs: 'warn', edited: 'warn', approved: 'ok', scheduled: 'gold', publishing: 'gold', sent: 'ok',
  partial: 'warn', held: 'warn', failed: 'bad', verify: 'warn',
}

export function deliveryStage(e: Entry): Stage {
  if (e.deliveries.some((d) => d.status === 'unknown')) return 'verify'
  if (e.status === 'published') {
    const confirmed = new Set(e.deliveries.filter((d) => d.status === 'sent').map((d) => d.channel_id))
    if (e.deliveries.length && e.destinations.some((id) => !confirmed.has(id))) return 'partial'
    return 'sent'
  }
  return e.status === 'cancelled' ? 'approved' : e.status
}

/** Every channel counts once, including a manual handoff with no receipt for the remaining destinations. */
export function deliverySummary(e: Entry): string {
  if (e.status === 'cancelled') return 'Cancelled'
  const counts = (status: string) => e.deliveries.filter((d) => d.status === status).length
  const missing = e.destinations.filter((id) => !e.deliveries.some((d) => d.channel_id === id)).length
  const words: string[] = []
  const add = (n: number, label: string) => { if (n) words.push(`${n} ${label}`) }
  add(counts('sent'), 'sent')
  add(counts('unknown'), 'to verify')
  add(counts('failed'), 'failed')
  add(counts('skipped'), 'skipped')
  add(counts('sending'), 'sending')
  if (missing && (e.deliveries.length || e.status === 'partial' || e.status === 'failed')) {
    add(missing, e.status === 'publishing' ? 'waiting' : 'without a receipt')
  }
  return words.join(' · ')
}

/** Prefer unresolved receipts, the next open entry, then the most recent completed entry. */
export function entryFor(c: Content, entries: Entry[], rev = c.latest_rev): Entry | undefined {
  const mine = entries.filter((e) => e.content_id === c.id && e.status !== 'cancelled' && e.rev === rev)
  return mine.find((e) => deliveryStage(e) === 'verify') ?? mine.find((e) => needsPerson(e, Date.now()))
    ?? mine.find((e) => e.status === 'publishing' || e.status === 'scheduled') ?? mine[mine.length - 1]
}

export function previousEntry(c: Content, entries: Entry[]): Entry | undefined {
  const previous = entries.filter((e) => e.content_id === c.id && e.status !== 'cancelled' && e.rev !== c.latest_rev)
  return previous.find((e) => needsPerson(e, Date.now())) ?? previous.find((e) => ['publishing', 'scheduled'].includes(e.status))
    ?? previous[previous.length - 1]
}

export function stageOf(c: Content, entries: Entry[]): Stage {
  const last = c.revisions[c.revisions.length - 1]
  if (!last.approved) return c.latest_approved_rev ? 'edited' : 'needs'
  const current = entryFor(c, entries)
  return current ? deliveryStage(current) : 'approved'
}

export function entriesByContent(entries: Entry[]): Map<number, Entry[]> {
  const grouped = new Map<number, Entry[]>()
  for (const e of entries) {
    const group = grouped.get(e.content_id) ?? []
    group.push(e)
    grouped.set(e.content_id, group)
  }
  return grouped
}

/** A failed or partly sent service over a week old is history: it stays in Services > Past, not on Home. */
export const STALE_MS = 7 * 86_400_000

/** Whether an entry is a problem that still waits on a person (Home's "Needs you" and its badge agree on this). */
export function needsPerson(e: Entry, now: number): boolean {
  if (e.deliveries.some((d) => d.status === 'unknown')) return true
  if (e.status === 'held') return true
  if (e.status === 'failed' || e.status === 'partial') return !e.acknowledged_at && now - +new Date(e.scheduled_at) < STALE_MS
  return false
}

/** The next live service a thumbnail can go on: the earliest one on the calendar (scheduled or held), else the earliest
 *  one waiting for its weekly date. A schedule given first wins when it has one coming up. */
export function nextService(content: Content[], entries: Entry[], seriesId?: number | null): { c: Content; at: string } | null {
  const now = Date.now()
  const list: { c: Content; at: string }[] = []
  for (const c of content) {
    if (c.archived_at || c.kind !== 'broadcast' || !c.media_id) continue
    const e = entries.filter((x) => x.content_id === c.id && x.live && (x.status === 'scheduled' || x.status === 'held') && +new Date(x.scheduled_at) > now)
      .sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at))[0]
    if (e) list.push({ c, at: e.scheduled_at })
    else if (c.airs?.state === 'waiting' && +new Date(c.airs.at) > now) list.push({ c, at: c.airs.at })
  }
  list.sort((a, b) => a.at.localeCompare(b.at))
  return (seriesId ? list.find((x) => x.c.series_id === seriesId) : undefined) ?? list[0] ?? null
}
