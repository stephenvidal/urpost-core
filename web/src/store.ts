import { createContext, useContext } from 'react'
import type { Channel, Content, Entry, Me } from './api'

export type Tab = 'today' | 'services' | 'calendar' | 'content' | 'library' | 'settings' | 'channels' | 'addons' | 'people' | 'brand' | 'streambox' | 'live' | 'pictures' | 'askai' | 'alerts' | 'appearance' | 'bin' | 'cutover' | 'backups' | 'account' | 'church' | 'cinematic' | 'program' | 'shares' | 'limits'

export type Open = { content?: number; entry?: number; schedule?: boolean | number; view?: 'upcoming' | 'past' | 'month' | 'schedules'; review?: boolean; waiting?: boolean; makePosts?: number; studio?: 'thumbnails' | 'files' | 'templates' | 'brand' }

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

export type Stage = 'needs' | 'edited' | 'approved' | 'scheduled' | 'sent'

/** Where a piece of content is on its path. Derived only from what the server says. */
export function stageOf(c: Content, entries: Entry[]): Stage {
  const mine = entries.filter((e) => e.content_id === c.id && e.status !== 'cancelled')
  const last = c.revisions[c.revisions.length - 1]
  if (mine.some((e) => e.status === 'published' || e.status === 'partial')) return last.approved ? 'sent' : 'edited'
  if (last.approved && mine.some((e) => e.rev === last.rev && ['scheduled', 'publishing', 'held', 'failed'].includes(e.status))) return 'scheduled'
  if (last.approved) return 'approved'
  return c.latest_approved_rev ? 'edited' : 'needs'
}
export const STAGE_LABEL: Record<Stage, string> = { needs: 'Needs approval', edited: 'Edited, needs approval', approved: 'Approved', scheduled: 'Scheduled', sent: 'Sent' }
export const STAGE_TONE: Record<Stage, 'warn' | 'ok' | 'gold'> = { needs: 'warn', edited: 'warn', approved: 'ok', scheduled: 'gold', sent: 'ok' }

/** A failed or partly sent service over a week old is history: it stays in Services > Past, not on Home. */
export const STALE_MS = 7 * 86_400_000

/** Whether an entry is a problem that still waits on a person (Home's "Needs you" and its badge agree on this). */
export function needsPerson(e: Entry, now: number): boolean {
  if (e.deliveries.some((d) => d.status === 'unknown')) return true
  if (e.status === 'held') return true
  if (e.status === 'failed' || e.status === 'partial') return !e.acknowledged_at && now - +new Date(e.scheduled_at) < STALE_MS
  return false
}
