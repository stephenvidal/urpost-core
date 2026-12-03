import { useEffect, useState } from 'react'
import { api, can, type Broadcast, type Entry } from '../api'
import { useStore } from '../store'
import { OpenSlots, SchedulesPanel } from './Services'
import { ScheduleWizard } from './ScheduleWizard'
import { dateLong, dayKey, ChannelTag, Empty, Field, Glyph, Icon, isoToZoned, Notice, PageHead, Pill, Sheet, Skeleton, timeOf, useDo, useLoad, useToast, zonedToIso, type Tone } from '../ui'

type View = 'upcoming' | 'past' | 'month' | 'schedules'
const VIEWS: { id: View; label: string }[] = [{ id: 'upcoming', label: 'Upcoming' }, { id: 'past', label: 'Past' }, { id: 'month', label: 'Calendar' }, { id: 'schedules', label: 'Schedules' }]
const TONE: Record<Entry['status'], Tone> = { scheduled: 'gold', publishing: 'gold', published: 'ok', partial: 'warn', failed: 'bad', held: 'warn', cancelled: '' }
const LABEL: Record<Entry['status'], string> = { scheduled: 'Scheduled', publishing: 'Sending', published: 'Sent', partial: 'Partly sent', failed: 'Failed', held: 'Held', cancelled: 'Cancelled' }

/** Older broadcasts stored times as "…+00:00Z", which Date can't read; drop the stray Z. */
const stamp = (s: string) => +new Date(s.replace(/([+-]\d\d:\d\d)Z$/, '$1'))

export function ServicesScreen() {
  const { me, content, entries, channels, ready, open, clearOpen } = useStore()
  const [view, setView] = useState<View>('upcoming')
  const [entryId, setEntryId] = useState<number | null>(null)
  const [scheduling, setScheduling] = useState<boolean | number | 'classic'>(false)
  const tz = me.org.timezone
  const title = (id: number) => content.find((c) => c.id === id)?.title || `Content ${id}`
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const tag = (id: number) => <ChannelTag key={id} provider={channels.find((c) => c.id === id)?.provider} name={channelName(id)} size={18} />

  useEffect(() => {
    if (open?.view) { setView(open.view); clearOpen() }
    else if (open?.entry) { setEntryId(open.entry); clearOpen() }
    else if (open?.schedule) { setScheduling(open.schedule); clearOpen() }
  }, [open, clearOpen])

  // Finished either way: a partly sent or failed entry is in the past and waits on Today, not in Upcoming.
  const done = (e: Entry) => ['published', 'partial', 'failed', 'cancelled'].includes(e.status)
  const shown = entries.filter((e) => (view === 'upcoming' ? !done(e) : view === 'past' ? done(e) : false))
    .sort((a, b) => (+new Date(a.scheduled_at) - +new Date(b.scheduled_at)) * (view === 'past' ? -1 : 1))
  const days = shown.reduce<{ key: string; at: string; items: Entry[] }[]>((acc, e) => {
    const k = dayKey(e.scheduled_at, tz)
    const g = acc.find((x) => x.key === k)
    if (g) g.items.push(e); else acc.push({ key: k, at: e.scheduled_at, items: [e] })
    return acc
  }, [])
  const todayKey = dayKey(new Date().toISOString(), tz)
  const current = entries.find((e) => e.id === entryId)

  return (
    <>
      <PageHead eyebrow={me.org.name} title="Services" help={`services.${view}`}>
        {can(me, 'schedule.edit') && <button className="btn primary" onClick={() => setScheduling(true)}><Icon name="plus" size={18} />Schedule a service</button>}
      </PageHead>
      <div><div className="seg" role="group" aria-label="View">
        {VIEWS.map((v) => <button key={v.id} aria-pressed={view === v.id} onClick={() => setView(v.id)}>{v.label}</button>)}
      </div></div>
      {view === 'upcoming' && <OpenSlots />}
      {view === 'schedules' && <SchedulesPanel />}
      {view === 'month' && <MonthView onOpen={setEntryId} />}

      {view !== 'schedules' && view !== 'month' && (!ready ? <Skeleton rows={3} /> : days.length === 0 ? (
        view === 'upcoming' ? (
          <Empty icon="calendar" title="No services coming up" action={can(me, 'schedule.edit') ? (
            <div className="cluster"><button className="btn primary" onClick={() => setView('schedules')}><Icon name="plus" size={18} />Add a weekly schedule</button>
              <button className="btn" onClick={() => setScheduling(true)}>Schedule one service</button></div>) : undefined}>
            A weekly schedule makes each week's date for you, and an approved recording fills it. For a one-off, schedule a single service.
          </Empty>
        ) : <Empty icon="history" title="Nothing has aired yet">Services that went out, with their receipts, show here.</Empty>
      ) : days.map((d) => {
        const [, m, dd] = d.key.split('-')
        const mon = new Date(Date.UTC(2000, Number(m) - 1, 1)).toLocaleString('en-US', { month: 'short', timeZone: 'UTC' })
        return (
          <section key={d.key} className={`day ${d.key === todayKey ? 'today' : ''}`} aria-label={dateLong(d.at, tz)}>
            <div className="date"><b>{Number(dd)}</b><span>{mon}</span></div>
            <div className="list">
              {d.items.map((e) => (
                <button className="row" key={e.id} onClick={() => setEntryId(e.id)}>
                  <span className="time">{timeOf(e.scheduled_at, tz)}</span>
                  <span className="row-main">
                    <span className="row-title">{title(e.content_id)}</span>
                    <span className="faint ctags">{e.destinations.length ? e.destinations.map(tag) : 'No channel'}</span>
                  </span>
                  <span className="stack-s" style={{ alignItems: 'flex-end' }}>{e.live && <Pill tone={e.status === 'publishing' ? 'live' : ''}>Live</Pill>}<Pill tone={TONE[e.status]}>{LABEL[e.status]}</Pill></span>
                </button>
              ))}
            </div>
          </section>
        )
      }))}

      {current && <EntrySheet e={current} onClose={() => setEntryId(null)} />}
      {scheduling === true && <ScheduleWizard onClose={() => setScheduling(false)} onClassic={() => setScheduling('classic')} />}
      {(typeof scheduling === 'number' || scheduling === 'classic') && <ScheduleSheet start={typeof scheduling === 'number' ? scheduling : undefined} onClose={() => setScheduling(false)} onOpenEntry={(id) => { setScheduling(false); setEntryId(id) }} />}
    </>
  )
}

function EntrySheet({ e, onClose }: { e: Entry; onClose: () => void }) {
  const { me, content, channels, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const [changing, setChanging] = useState(false)
  const t = content.find((c) => c.id === e.content_id)?.title || `Content ${e.content_id}`
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const edit = can(me, 'schedule.edit')
  const act = (fn: () => Promise<unknown>, msg: string) => run(async () => { await fn(); await refresh() }, msg)
  return (
    <Sheet title={t} eyebrow={`${dateLong(e.scheduled_at, tz)} · ${timeOf(e.scheduled_at, tz)}`} onClose={onClose}>
      <div className="cluster">{!e.live && <Pill tone={TONE[e.status]}>{LABEL[e.status]}</Pill>}<span className="faint">Revision {e.rev} · {tz}</span></div>
      {e.note && <div className="notice warn"><Icon name="alert" size={18} /><div>{e.note}</div></div>}
      {e.live && <LivePanel e={e} />}
      {!e.live && <div className="stack">
        <p className="eyebrow">Channels</p>
        <div className="list">
          {(e.deliveries.length ? e.deliveries.map((d) => ({ id: d.channel_id, d })) : e.destinations.map((id) => ({ id, d: null }))).map(({ id, d }) => (
            <div className="row" key={id} style={{ alignItems: 'flex-start' }}>
              <Glyph name="send" tone={d?.status === 'sent' ? 'ok' : d?.status === 'failed' || d?.status === 'unknown' ? 'bad' : ''} />
              <span className="row-main">
                <span className="row-title"><ChannelTag provider={channels.find((c) => c.id === id)?.provider} name={channelName(id)} label /></span>
                <span className="muted">{d ? d.status[0].toUpperCase() + d.status.slice(1) : 'Waiting'}{d?.error ? ` · ${d.error}` : ''}</span>
                {d?.url && <a href={d.url} target="_blank" rel="noreferrer">Open the post</a>}
                {edit && d && (d.status === 'unknown' || d.status === 'failed') && (
                  <span className="cluster" style={{ marginTop: 6 }}>
                    {d.status === 'unknown' && <button className="btn sm" disabled={busy} onClick={() => void act(() => api.resolve(e.id, id, 'sent'), 'Marked as posted')}>It was posted</button>}
                    <button className="btn sm" disabled={busy} onClick={() => void act(() => api.resolve(e.id, id, 'resend'), 'Will send again')}>Send again</button>
                  </span>
                )}
              </span>
            </div>
          ))}
        </div>
      </div>}
      {edit && !e.live && (e.status === 'partial' || e.status === 'failed') && <button className="btn primary" disabled={busy} onClick={() => void act(() => api.retryEntry(e.id), 'Trying again')}>Try the failed ones again</button>}
      {edit && (e.status === 'partial' || e.status === 'failed') && !e.deliveries.some((d) => d.status === 'unknown') && (e.acknowledged_at
        ? <div className="cluster"><span className="faint">Reviewed. It no longer shows on Home.</span><button className="btn sm quiet" disabled={busy} onClick={() => void act(() => api.acknowledgeEntry(e.id, true), 'Back on Home')}>Undo</button></div>
        : <button className="btn" disabled={busy} onClick={async () => { await act(() => api.acknowledgeEntry(e.id), 'Marked as reviewed'); onClose() }}><Icon name="check" size={18} />Mark as reviewed</button>)}
      {edit && (e.status === 'scheduled' || e.status === 'held') && (changing
        ? <ChangeForm e={e} onDone={() => setChanging(false)} />
        : confirm
          ? <div className="cluster"><button className="btn danger" disabled={busy} onClick={async () => { await act(() => api.changeEntry(e.id, { status: 'cancelled' }), 'Cancelled'); onClose() }}>Yes, cancel it</button><button className="btn" onClick={() => setConfirm(false)}>Keep it</button></div>
          : <div className="cluster">
              <button className={e.status === 'held' ? 'btn primary' : 'btn'} onClick={() => setChanging(true)}><Icon name="edit" size={18} />{e.status === 'held' ? 'Pick a new time' : 'Change time or channels'}</button>
              <button className="btn quiet danger" onClick={() => setConfirm(true)}>Cancel this</button>
            </div>)}
    </Sheet>
  )
}

/** Moves a scheduled entry, or changes where it goes. A held entry picked up at a new time goes back on the schedule. */
function ChangeForm({ e, onDone }: { e: Entry; onDone: () => void }) {
  const { me, channels: all, refresh } = useStore()
  const tz = me.org.timezone
  const providers = useLoad(() => api.providers())
  const live = new Set((providers.data ?? []).filter((p) => p.live).map((p) => p.key))
  // A live broadcast can only move to channels that take a live stream.
  const channels = all.filter((c) => !c.removed && (!e.live || live.has(c.provider) || e.destinations.includes(c.id)))
  const [f, setF] = useState({ at: isoToZoned(e.scheduled_at, tz), dest: e.destinations.filter((id) => channels.some((c) => c.id === id)) })
  const { busy, run } = useDo()
  return (
    <form className="stack" onSubmit={async (ev) => {
      ev.preventDefault()
      const b: Record<string, unknown> = { scheduled_at: zonedToIso(f.at, tz), destinations: f.dest }
      if (e.status === 'held') b.status = 'scheduled'
      if (await run(() => api.changeEntry(e.id, b), 'Changed')) { await refresh(); onDone() }
    }}>
      <Field label={`When (${tz})`}><input className="input" type="datetime-local" value={f.at} onChange={(ev) => setF({ ...f, at: ev.target.value })} required /></Field>
      <div className="stack-s"><span className="eyebrow">Where</span>
        {channels.map((c) => (
          <label className="check" key={c.id}>
            <input type="checkbox" checked={f.dest.includes(c.id)} onChange={(ev) => setF({ ...f, dest: ev.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) })} />
            <ChannelTag provider={c.provider} name={c.name} label />{c.status !== 'connected' && <span className="faint">login not checked</span>}
          </label>
        ))}
      </div>
      {e.live && <p className="faint">A live event already set up on a platform is taken down and set up again for the new time.</p>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || !f.at || f.dest.length === 0}>Save changes</button>
        <button type="button" className="btn" onClick={onDone}>Keep as it was</button>
      </div>
    </form>
  )
}

function ScheduleSheet({ start, onClose, onOpenEntry }: { start?: number; onClose: () => void; onOpenEntry: (entryId: number) => void }) {
  const { me, content, entries, channels: all, refresh, go } = useStore()
  const channels = all.filter((c) => !c.removed)
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const toast = useToast()
  const live = (c: { kind: string; media_id: number | null }) => c.kind === 'broadcast' && !!c.media_id
  // A live service has one place on the calendar: once it has one, it is moved there, never scheduled again.
  const placed = (id: number) => entries.find((e) => e.content_id === id && ['scheduled', 'held', 'publishing'].includes(e.status))
  // Only approved content, and only its newest approved revision: an older one would air words a person already replaced.
  const ok = content.filter((c) => !c.archived_at && c.latest_approved_rev !== null)
  const choices = ok.filter((c) => !(live(c) && placed(c.id))).map((c) => ({ key: `${c.id}:${c.latest_approved_rev}`, label: `${c.title || `Content ${c.id}`}${c.latest_approved_rev !== c.latest_rev ? ' (approved version; newer edits wait for approval)' : ''}` }))
  const already = ok.filter((c) => live(c) && placed(c.id)).map((c) => ({ c, e: placed(c.id)! }))
  const first = choices.find((x) => Number(x.key.split(':')[0]) === start)
  const [f, setF] = useState(() => {
    const c = content.find((x) => x.id === start)
    const series = c?.airs && 'destinations' in c.airs ? c.airs.destinations : []
    return { key: first?.key ?? '', at: '', dest: series.filter((id) => channels.some((ch) => ch.id === id)), privacy: me.org.church?.default_privacy ?? 'public' }
  })
  const isLive = (() => { const c = content.find((x) => x.id === Number(f.key.split(':')[0])); return !!c && live(c) })()
  const alreadyList = already.length > 0 && (
    <div className="stack-s">
      <span className="faint">Already on the calendar. To move one, open it and change its time instead of scheduling it again:</span>
      <div className="list">{already.map(({ c, e }) => <button type="button" key={c.id} className="row" style={{ minHeight: 0 }} onClick={() => onOpenEntry(e.id)}><Glyph name="calendar" /><span className="row-main"><span className="row-title">{c.title}</span><span className="faint">{dateLong(e.scheduled_at, tz)}, {timeOf(e.scheduled_at, tz)} · Change time</span></span><span className="chev"><Icon name="chevron" size={18} /></span></button>)}</div>
    </div>
  )
  const ready = channels.filter((c) => c.status === 'connected')
  const toYouTube = f.dest.some((id) => channels.find((c) => c.id === id)?.provider === 'youtube')
  const askPrivacy = isLive || toYouTube
  return (
    <Sheet title="Schedule" eyebrow="Approved content only" onClose={onClose}>
      {choices.length === 0 && already.length > 0 ? <div className="stack"><Notice tone="ok">Everything approved is already on the calendar.</Notice>{alreadyList}</div> : choices.length === 0 ? <div className="notice"><Icon name="alert" size={18} /><div className="stack-s"><span>Nothing is approved yet. Only approved content can be scheduled.</span><span>Uploaded a service video? Open it in Studio › Files and choose <strong>Use as a service</strong>, then have an Admin approve it.</span><span><button type="button" className="btn sm" onClick={() => { onClose(); go('library', { studio: 'files' }) }}>Open Studio</button>{' '}<button type="button" className="btn sm" onClick={() => { onClose(); go('content') }}>Review posts</button></span></div></div> : (
        <form className="stack" onSubmit={async (e) => {
          e.preventDefault()
          const [id, rev] = f.key.split(':').map(Number)
          let warn: string | undefined
          if (await run(async () => { const r = await api.schedule({ content_id: id, rev, scheduled_at: zonedToIso(f.at, tz), destinations: f.dest, ...(askPrivacy ? { privacy: f.privacy } : {}) }); warn = r.warnings?.[0]; return true }, 'Scheduled')) { if (warn) toast(warn, 'bad'); await refresh(); onClose() }
        }}>
          <Field label="What"><select className="select" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} required>
            <option value="" disabled>Choose…</option>{choices.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
          {alreadyList}
          <Field label={`When (${tz})`}><input className="input" type="datetime-local" value={f.at} onChange={(e) => setF({ ...f, at: e.target.value })} required /></Field>
          {askPrivacy && <Field label="Who can watch on YouTube"><select className="select" value={f.privacy} onChange={(e) => setF({ ...f, privacy: e.target.value })}><option value="public">Public</option><option value="unlisted">Unlisted (a rehearsal)</option><option value="private">Private</option></select></Field>}
          {isLive && <div className="notice"><Icon name="video" size={18} /><div>This plays its recording live. It goes on air at that time on each channel, and the checks run the day before, an hour before and 15 minutes before.</div></div>}
          <div className="stack-s"><span className="eyebrow">Where</span>
            {channels.length === 0 ? <p className="muted">Add a channel first.</p> : channels.map((c) => (
              <label className="check" key={c.id}>
                <input type="checkbox" checked={f.dest.includes(c.id)} onChange={(e) => setF({ ...f, dest: e.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) })} />
                <ChannelTag provider={c.provider} name={c.name} label />{c.status !== 'connected' && <span className="faint">login not checked</span>}
              </label>
            ))}
          </div>
          {ready.length < channels.length && <p className="faint">A channel must pass "Check login" before anything is sent to it.</p>}
          <p className="muted">It goes out at that time exactly as approved. If it is missed by more than 2 hours it is held for you instead.</p>
          <button className="btn primary block" disabled={busy || !f.key || !f.at || f.dest.length === 0}>Schedule</button>
        </form>
      )}
    </Sheet>
  )
}

const fmtDur = (s: number) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`
const BC_LABEL: Record<string, string> = { scheduled: 'Waiting', priming: 'Setting up', primed: 'Set up', starting: 'Going live', live: 'On air', finalizing: 'Closing out', completed: 'Finished', recovery_required: 'Needs a person', canceled: 'Not going live' }

/** A live broadcast's own view: pre-flight checks before, live health while on air, the honest receipt after. */
function LivePanel({ e }: { e: Entry }) {
  const { me, channels, refresh } = useStore()
  const bc = useLoad(() => api.broadcast(e.id))
  const { busy, run } = useDo()
  const b: Broadcast | null = bc.data
  const running = b ? ['starting', 'live', 'finalizing'].includes(b.status) || b.checking : false
  useEffect(() => {
    const t = window.setInterval(() => void bc.reload(), running ? 5000 : 20000)  // health refreshes while on air
    return () => window.clearInterval(t)
  }, [running, bc.reload])
  if (!b) return <Skeleton rows={1} />
  const edit = can(me, 'schedule.edit')
  const latest = Object.values(b.checks).sort((x, y) => stamp(y.at) - stamp(x.at))[0]
  return (
    <div className="stack">
      <div className="cluster">
        <Pill tone={b.status === 'live' ? 'live' : b.status === 'completed' ? 'ok' : b.status === 'recovery_required' ? 'bad' : 'gold'}>{BC_LABEL[b.status] ?? b.status}</Pill>
        <span className="faint">{b.duration_s ? `${fmtDur(b.duration_s)} recording` : 'Length unknown'} · {b.privacy}</span>
      </div>
      <p className="eyebrow">Destinations</p>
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
      {latest && (
        <div className="stack">
          <p className="eyebrow">Last pre-flight check · {latest.ok ? 'all clear' : 'problems found'}</p>
          <div className="list">
            {latest.items.map((i) => (
              <div className="row" key={i.label} style={{ minHeight: 0, padding: '10px 16px' }}>
                <Icon name={i.ok ? 'check' : 'alert'} size={18} />
                <span className="row-main"><span className={i.ok ? 'muted' : 'row-title'}>{i.label}</span>{i.detail && <span className="faint">{i.detail}</span>}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      <div className="cluster">
        {edit && ['scheduled', 'primed'].includes(b.status) && <button className="btn" disabled={busy || b.checking} onClick={() => void run(async () => { await api.runChecks(e.id); await bc.reload() }, 'Running the checks')}>{b.checking ? 'Checking…' : 'Run checks now'}</button>}
        {edit && b.status === 'live' && <button className="btn danger" disabled={busy} onClick={() => void run(async () => { await api.stopBroadcast(e.id); await bc.reload() }, 'Stopping')}>End the broadcast</button>}
        {edit && b.status === 'recovery_required' && <button className="btn primary" disabled={busy} onClick={() => void run(async () => { await api.closeBroadcast(e.id); await bc.reload(); await refresh() }, 'Closed')}>I checked each channel. Close it</button>}
      </div>
    </div>
  )
}

/** A month at a glance: services on their day, and open dates from the schedules. */
function MonthView({ onOpen }: { onOpen: (id: number) => void }) {
  const { me, entries, content } = useStore()
  const tz = me.org.timezone
  const [offset, setOffset] = useState(0)
  const series = useLoad(() => api.series())
  const base = new Date(); base.setDate(1); base.setMonth(base.getMonth() + offset)
  const y = base.getFullYear(), m = base.getMonth()
  const first = new Date(y, m, 1).getDay(), days = new Date(y, m + 1, 0).getDate()
  const key = (d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
  const byDay = new Map<string, { id?: number; label: string; tone: Tone }[]>()
  const push = (k: string, v: { id?: number; label: string; tone: Tone }) => byDay.set(k, [...(byDay.get(k) ?? []), v])
  for (const e of entries.filter((x) => x.status !== 'cancelled')) push(dayKey(e.scheduled_at, tz), { id: e.id, label: content.find((c) => c.id === e.content_id)?.title || 'Service', tone: e.live ? 'live' : 'ok' })
  for (const s of series.data ?? []) for (const x of s.slots.filter((q) => q.status === 'open')) push(dayKey(x.scheduled_at, tz), { label: `${x.default_title || s.name} (open)`, tone: 'warn' })
  const today = dayKey(new Date().toISOString(), tz)
  const cells = [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)]
  return (
    <section className="stack">
      <div className="spread">
        <button className="btn sm" aria-label="Previous month" onClick={() => setOffset(offset - 1)}><span style={{ display: "inline-flex", transform: "rotate(180deg)" }}><Icon name="chevron" size={16} /></span></button>
        <strong className="h-card">{base.toLocaleString('en-US', { month: 'long', year: 'numeric' })}</strong>
        <button className="btn sm" aria-label="Next month" onClick={() => setOffset(offset + 1)}><Icon name="chevron" size={16} /></button>
      </div>
      <div className="month" role="grid" aria-label="Month">
        {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((d, i) => <span className="mh" key={i}>{d}</span>)}
        {cells.map((d, i) => d === null ? <span key={`b${i}`} /> : (
          <div key={d} className={`mc ${key(d) === today ? 'today' : ''}`}>
            <b className="num">{d}</b>
            {(byDay.get(key(d)) ?? []).map((v, j) => <button key={j} className={`mv ${v.tone}`} disabled={!v.id} title={v.label} onClick={() => v.id && onOpen(v.id)}>{v.label}</button>)}
          </div>
        ))}
      </div>
      <p className="faint">Green is scheduled, red is live, amber is a date still waiting for a recording.</p>
    </section>
  )
}
