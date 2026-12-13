import { ShiftLog } from '../workspace/Operations'
import { useEffect, useState } from 'react'
import { api, can, type Broadcast, type Entry, type Reach } from '../api'
import { useStore } from '../store'
import { ChannelTag, Glyph, Icon, Pill, Skeleton, dateShort, timeOf, useDo, useLoad } from '../ui'

/** One live service in one sheet: Details (what airs), Pre-flight (the checks before) and Receipt (what happened, with
 *  how many people it reached). Used by the service sheet in Posts and the calendar entry sheet in Services. */
export type SvcTab = 'details' | 'preflight' | 'receipt'

const stamp = (s: string) => +new Date(s.replace(/([+-]\d\d:\d\d)Z$/, '$1'))
const fmtDur = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`
export const BC_LABEL: Record<string, string> = { scheduled: 'Waiting', priming: 'Setting up', primed: 'Set up', starting: 'Going live', live: 'On air', finalizing: 'Closing out', completed: 'Finished', recovery_required: 'Needs a person', canceled: 'Not going live' }
const STAGE: Record<string, string> = { day: 'The day before', hour: 'An hour before', final: '15 minutes before', manual: 'On request' }
const STAGE_ORDER = ['day', 'hour', 'final', 'manual']

/** The calendar entry a live service airs from: the open one, else the newest that went out. */
export function serviceEntry(entries: Entry[], contentId: number): Entry | null {
  const mine = entries.filter((e) => e.content_id === contentId && e.live && e.status !== 'cancelled')
  const open = mine.find((e) => ['scheduled', 'held', 'publishing'].includes(e.status))
  return open ?? [...mine].sort((a, b) => stamp(b.scheduled_at) - stamp(a.scheduled_at))[0] ?? null
}

export function useBroadcast(entryId: number | null) {
  const bc = useLoad(() => (entryId ? api.broadcast(entryId).then((b) => ({ b }), () => ({ b: null })) : Promise.resolve({ b: null })))
  const b: Broadcast | null = bc.data?.b ?? null
  const loaded = bc.data !== null
  const running = b ? ['starting', 'live', 'finalizing'].includes(b.status) || b.checking : false
  useEffect(() => {
    if (!entryId) return
    const t = window.setInterval(() => void bc.reload(), running ? 5000 : 20000)  // health refreshes while on air
    return () => window.clearInterval(t)
  }, [running, bc.reload, entryId])
  return { b, loaded, reload: bc.reload }
}

const latestCheck = (b: Broadcast | null) => (b ? Object.values(b.checks).sort((x, y) => stamp(y.at) - stamp(x.at))[0] : undefined)

export function ServiceTabBar({ tab, onTab, b }: { tab: SvcTab; onTab: (t: SvcTab) => void; b: Broadcast | null }) {
  const check = latestCheck(b)
  const ended = !!b && ['completed', 'recovery_required', 'canceled'].includes(b.status)
  const tabs: [SvcTab, string, string | null][] = [
    ['details', 'Details', null],
    ['preflight', 'Pre-flight', check ? (check.ok ? 'ok' : 'bad') : null],
    ['receipt', ended || b?.status === 'live' ? (b?.status === 'live' ? 'On air' : 'Receipt') : 'Receipt', b?.status === 'live' ? 'bad' : ended ? (b?.status === 'completed' ? 'ok' : 'bad') : null],
  ]
  return (
    <div className="sheet-tabs" role="tablist" aria-label="Service">
      {tabs.map(([k, label, dot]) => (
        <button key={k} role="tab" aria-selected={tab === k} onClick={() => onTab(k)}>
          {label}{dot && <span className={`dot ${dot}`} aria-hidden="true" />}
        </button>
      ))}
    </div>
  )
}

/** Every pre-flight check that ran (the day before, an hour before, 15 minutes before, on request) and Run checks now. */
export function PreflightTab({ entryId, b, reload }: { entryId: number; b: Broadcast | null; reload: () => Promise<unknown> }) {
  const { me } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  if (!b) return <Skeleton rows={2} />
  const runs = Object.entries(b.checks).sort(([x], [y]) => STAGE_ORDER.indexOf(x) - STAGE_ORDER.indexOf(y))
  const canRun = can(me, 'schedule.edit') && ['scheduled', 'primed'].includes(b.status)
  return (
    <div className="stack">
      <p className="muted" style={{ margin: 0 }}>urPost checks the recording, the logins, each platform's event and the stream servers the day before, an hour before and 15 minutes before. Nothing goes on air late.</p>
      {canRun && <ShiftLog entryId={entryId} stage={b.status} />}
      {runs.length === 0 && <div className="notice"><Icon name="clock" size={18} /><div>No checks have run yet. The first runs the day before the service.</div></div>}
      {runs.map(([stage, c]) => (
        <div className="stack-s" key={stage}>
          <span className="spread"><span className="eyebrow">{STAGE[stage] ?? stage} · {dateShort(c.at, tz)}, {timeOf(c.at, tz)}</span><Pill tone={c.ok ? 'ok' : 'bad'}>{c.ok ? 'All clear' : 'Problems found'}</Pill></span>
          <div className="list">
            {c.items.map((i) => (
              <div className="row compact" key={i.label}>
                <Icon name={i.ok ? 'check' : 'alert'} size={18} />
                <span className="row-main"><span className={i.ok ? 'muted' : 'row-title'}>{i.label}</span>{i.detail && <span className="faint">{i.detail}</span>}</span>
              </div>
            ))}
          </div>
        </div>
      ))}
      {canRun && <div><button className="btn" disabled={busy || b.checking} onClick={() => void run(async () => { await api.runChecks(entryId); await reload() }, 'Running the checks')}>{b.checking ? 'Checking…' : 'Run checks now'}</button></div>}
    </div>
  )
}

/** What happened on each channel (live health while on air, the honest receipt after) and the reach numbers. */
export function ReceiptTab({ entryId, b, reload }: { entryId: number; b: Broadcast | null; reload: () => Promise<unknown> }) {
  const { me, channels, refresh, go, entries } = useStore()
  const aired = entries.find(e => e.id === entryId)
  const tz = me.org.timezone
  const { busy, run } = useDo()
  if (!b) return <Skeleton rows={2} />
  const edit = can(me, 'schedule.edit')
  const before = ['scheduled', 'priming', 'primed'].includes(b.status)
  return (
    <div className="stack">
      <div className="cluster">
        <Pill tone={b.status === 'live' ? 'live' : b.status === 'completed' ? 'ok' : b.status === 'recovery_required' ? 'bad' : 'gold'}>{BC_LABEL[b.status] ?? b.status}</Pill>
        <span className="faint">{b.duration_s ? `${fmtDur(b.duration_s)} long` : 'Length unknown'} · {b.privacy}{b.started_at ? ` · started ${timeOf(b.started_at, tz)}` : ''}{b.ended_at ? `, ended ${timeOf(b.ended_at, tz)}` : ''}</span>
      </div>
      {b.status === 'completed' && aired && can(me, 'content.write') && <div><button className="btn primary" onClick={() => go('week', { content: aired.content_id, rev: aired.rev ?? undefined })}><Icon name="spark" size={18} />Open weekly studio</button></div>}
      {before && <p className="muted" style={{ margin: 0 }}>The receipt is written when the service ends. While it's on air this shows each channel's health and how many are watching.</p>}
      {b.reason && <div className="notice warn"><Icon name="alert" size={18} /><div>{b.reason}</div></div>}
      {!before && <ShiftLog entryId={entryId} stage={b.status} />}
      {!before && <ReachStats entryId={entryId} live={b.status === 'live'} />}
      <p className="eyebrow" style={{ margin: 0 }}>Channels</p>
      <div className="list">
        {b.destinations.length === 0 && <div className="row"><span className="muted">Each channel is set up shortly before the start.</span></div>}
        {b.destinations.map((d) => (
          <div className="row" key={d.channel_id} style={{ alignItems: 'flex-start' }}>
            <Glyph name="video" tone={d.status === 'live' ? 'live' : d.status === 'ended' ? 'ok' : d.status === 'failed' ? 'bad' : d.status === 'reconnecting' || d.status === 'retrying' ? 'warn' : ''} />
            <span className="row-main">
              <span className="row-title"><ChannelTag provider={channels.find((c) => c.id === d.channel_id)?.provider} name={d.channel ?? ''} label /></span>
              <span className="muted">{d.status[0].toUpperCase() + d.status.slice(1)}{d.live ? ` · ${d.live.drops} drop${d.live.drops === 1 ? '' : 's'}${d.live.off_air_s ? `, ${d.live.off_air_s}s off air` : ''}${d.live.behind_s ? `, ${d.live.behind_s}s behind` : ''}` : ''}</span>
              {d.live?.backup && <span className="faint">Backup feed: {d.live.backup.phase}{d.live.viewer_off_air_s ? ` · viewers off air ${d.live.viewer_off_air_s}s` : ''}</span>}
              {d.summary && <span className="muted">{d.summary}</span>}
              {d.error && !d.summary && <span className="muted">{d.error}</span>}
              {d.watch_url && <a href={d.watch_url} target="_blank" rel="noreferrer">Watch page</a>}
            </span>
          </div>
        ))}
      </div>
      <div className="cluster">
        {edit && b.status === 'live' && <button className="btn danger" disabled={busy} onClick={() => void run(async () => { await api.stopBroadcast(entryId); await reload() }, 'Stopping')}>End the broadcast</button>}
        {edit && b.status === 'recovery_required' && <button className="btn primary" disabled={busy} onClick={() => void run(async () => { await api.closeBroadcast(entryId); await reload(); await refresh() }, 'Closed')}>I checked each channel. Close it</button>}
      </div>
    </div>
  )
}

const n = (v: number | null | undefined) => (typeof v === 'number' ? v.toLocaleString('en-US') : '–')

/** Viewers and replay numbers from YouTube and Facebook (read-only). */
export function ReachStats({ entryId, live, room }: { entryId: number; live?: boolean; room?: boolean }) {
  const { me } = useStore()
  const tz = me.org.timezone
  const [r, setR] = useState<Reach | null | undefined>(undefined)
  useEffect(() => {
    let on = true
    const get = () => api.reachEntry(entryId).then((x) => on && setR(x)).catch(() => on && setR(null))
    void get()
    const t = live ? window.setInterval(get, 30000) : 0
    return () => { on = false; if (t) window.clearInterval(t) }
  }, [entryId, live])
  if (r === undefined) return <Skeleton rows={1} height={70} />
  if (!r || !r.any) return <p className="faint" style={{ margin: 0 }}>Viewer numbers are read from YouTube and Facebook only. {r ? 'This service went to neither.' : ''}</p>
  const t = r.totals
  const next = r.channels.map((c) => c.next_read_at).filter(Boolean).sort()[0]
  const errs = r.channels.filter((c) => c.error)
  const counted = r.channels.filter((c) => c.counted)
  const note = `${live ? 'Read about once a minute while on air.' : next ? `Replay numbers are read again ${dateShort(next, tz)}, ${timeOf(next, tz)}.` : 'Final numbers: read a week after the service.'} Average watch time isn't read (it needs extra platform permissions).`
  if (room) {
    // The control room: laid out like the destination cards above it (same padding, plain numbers, no tiles).
    return (
      <>
        <div className="lr-stats four">
          {live ? <div><b className="num">{n(t.live_now)}</b><span>watching now</span></div> : <div><b className="num">{n(t.views)}</b><span>views so far</span></div>}
          <div><b className="num">{n(t.peak_live)}</b><span>most at once</span></div>
          <div><b className="num">{n(t.likes)}</b><span>likes</span></div>
          <div><b className="num">{n(t.comments)}</b><span>comments{t.prayer ? ` · ${t.prayer} prayer` : ''}</span></div>
        </div>
        {counted.length > 1 && (
          <div className="lr-reach-rows">
            {counted.map((c) => (
              <div key={c.channel_id}>
                <ChannelTag provider={c.provider} name={c.channel} />
                <span className="faint num">{live ? `${n(c.live_now)} watching · ` : `${n(c.views)} views · `}{n(c.peak_live)} at most{c.error ? ` · ${c.error}` : ''}</span>
              </div>
            ))}
          </div>
        )}
        {counted.length === 1 && errs[0] && <span className="faint">{errs[0].error}</span>}
        <p className="faint">{note}</p>
      </>
    )
  }
  return (
    <div className="stack-s">
      <p className="eyebrow" style={{ margin: 0 }}>Reach</p>
      <div className="stats">
        {live ? <div><b>{n(t.live_now)}</b><span>Watching now</span></div> : <div><b>{n(t.views)}</b><span>Views so far</span></div>}
        <div><b>{n(t.peak_live)}</b><span>Most at once</span></div>
        <div><b>{n(t.likes)}</b><span>Likes</span></div>
        <div><b>{n(t.comments)}</b><span>Comments{t.prayer ? ` · ${t.prayer} prayer` : ''}</span></div>
      </div>
      {r.channels.filter((c) => c.counted).length > 1 && (
        <div className="list">
          {r.channels.filter((c) => c.counted).map((c) => (
            <div className="row compact" key={c.channel_id}>
              <span className="row-main">
                <ChannelTag provider={c.provider} name={c.channel} label />
                <span className="faint">{live ? `${n(c.live_now)} watching · ` : `${n(c.views)} views · `}{n(c.peak_live)} at most{c.error ? ` · ${c.error}` : ''}</span>
              </span>
            </div>
          ))}
        </div>
      )}
      {r.channels.filter((c) => c.counted).length === 1 && errs[0] && <span className="faint">{errs[0].error}</span>}
      <span className="faint">{note}</span>
    </div>
  )
}
