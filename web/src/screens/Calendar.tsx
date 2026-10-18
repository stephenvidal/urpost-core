import { useEffect, useState } from 'react'
import { api, can, type Entry } from '../api'
import { useStore } from '../store'
import { dateLong, dayKey, Empty, Field, Glyph, Icon, PageHead, Pill, Sheet, Skeleton, timeOf, useDo, zonedToIso, type Tone } from '../ui'

type View = 'upcoming' | 'past' | 'all'
const TONE: Record<Entry['status'], Tone> = { scheduled: 'gold', publishing: 'gold', published: 'ok', partial: 'warn', failed: 'bad', held: 'warn', cancelled: '' }
const LABEL: Record<Entry['status'], string> = { scheduled: 'Scheduled', publishing: 'Sending', published: 'Sent', partial: 'Partly sent', failed: 'Failed', held: 'Held', cancelled: 'Cancelled' }

export function CalendarScreen() {
  const { me, content, entries, channels, ready, open, clearOpen } = useStore()
  const [view, setView] = useState<View>('upcoming')
  const [entryId, setEntryId] = useState<number | null>(null)
  const [scheduling, setScheduling] = useState(false)
  const tz = me.org.timezone
  const title = (id: number) => content.find((c) => c.id === id)?.title || `Content ${id}`
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`

  useEffect(() => {
    if (open?.entry) { setEntryId(open.entry); clearOpen() }
    else if (open?.schedule) { setScheduling(true); clearOpen() }
  }, [open, clearOpen])

  const done = (e: Entry) => ['published', 'cancelled'].includes(e.status)
  const shown = entries.filter((e) => (view === 'all' ? true : view === 'upcoming' ? !done(e) : done(e)))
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
      <PageHead eyebrow="Calendar" title="What goes out">
        {can(me, 'schedule.edit') && <button className="btn primary" onClick={() => setScheduling(true)}><Icon name="plus" size={18} />Schedule</button>}
      </PageHead>
      <div><div className="seg" role="group" aria-label="View">
        {(['upcoming', 'past', 'all'] as View[]).map((v) => <button key={v} aria-pressed={view === v} onClick={() => setView(v)}>{v[0].toUpperCase() + v.slice(1)}</button>)}
      </div></div>

      {!ready ? <Skeleton rows={3} /> : days.length === 0 ? (
        <Empty icon="calendar" title="Nothing here" action={can(me, 'schedule.edit') && view === 'upcoming' ? <button className="btn primary" onClick={() => setScheduling(true)}>Schedule something</button> : undefined}>
          Approved content you schedule appears on its day.
        </Empty>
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
                    <span className="faint clip">{e.destinations.map(channelName).join(' · ') || 'No channel'}</span>
                  </span>
                  <Pill tone={TONE[e.status]}>{LABEL[e.status]}</Pill>
                </button>
              ))}
            </div>
          </section>
        )
      })}

      {current && <EntrySheet e={current} onClose={() => setEntryId(null)} />}
      {scheduling && <ScheduleSheet onClose={() => setScheduling(false)} />}
    </>
  )
}

function EntrySheet({ e, onClose }: { e: Entry; onClose: () => void }) {
  const { me, content, channels, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const t = content.find((c) => c.id === e.content_id)?.title || `Content ${e.content_id}`
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const edit = can(me, 'schedule.edit')
  const act = (fn: () => Promise<unknown>, msg: string) => run(async () => { await fn(); await refresh() }, msg)
  return (
    <Sheet title={t} eyebrow={`${dateLong(e.scheduled_at, tz)} · ${timeOf(e.scheduled_at, tz)}`} onClose={onClose}>
      <div className="cluster"><Pill tone={TONE[e.status]}>{LABEL[e.status]}</Pill><span className="faint">Revision {e.rev} · {tz}</span></div>
      {e.note && <div className="notice warn"><Icon name="alert" size={18} /><div>{e.note}</div></div>}
      <div className="stack">
        <p className="eyebrow">Channels</p>
        <div className="list">
          {(e.deliveries.length ? e.deliveries.map((d) => ({ id: d.channel_id, d })) : e.destinations.map((id) => ({ id, d: null }))).map(({ id, d }) => (
            <div className="row" key={id} style={{ alignItems: 'flex-start' }}>
              <Glyph name="send" tone={d?.status === 'sent' ? 'ok' : d?.status === 'failed' || d?.status === 'unknown' ? 'bad' : ''} />
              <span className="row-main">
                <span className="row-title">{channelName(id)}</span>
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
      </div>
      {edit && (e.status === 'partial' || e.status === 'failed') && <button className="btn primary" disabled={busy} onClick={() => void act(() => api.retryEntry(e.id), 'Trying again')}>Try the failed ones again</button>}
      {edit && (e.status === 'scheduled' || e.status === 'held') && (confirm
        ? <div className="cluster"><button className="btn danger" disabled={busy} onClick={async () => { await act(() => api.changeEntry(e.id, { status: 'cancelled' }), 'Cancelled'); onClose() }}>Yes, cancel it</button><button className="btn" onClick={() => setConfirm(false)}>Keep it</button></div>
        : <button className="btn danger" onClick={() => setConfirm(true)}>Cancel this</button>)}
    </Sheet>
  )
}

function ScheduleSheet({ onClose }: { onClose: () => void }) {
  const { me, content, channels, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [f, setF] = useState({ key: '', at: '', dest: [] as number[] })
  // Only approved revisions can be scheduled.
  const choices = content.flatMap((c) => c.revisions.filter((r) => r.approved).map((r) => ({ key: `${c.id}:${r.rev}`, label: `${c.title || `Content ${c.id}`} (revision ${r.rev})` })))
  const ready = channels.filter((c) => c.status === 'connected')
  return (
    <Sheet title="Schedule" eyebrow="Approved content only" onClose={onClose}>
      {choices.length === 0 ? <div className="notice"><Icon name="alert" size={18} /><div>Nothing is approved yet. Approve a piece of content first.</div></div> : (
        <form className="stack" onSubmit={async (e) => {
          e.preventDefault()
          const [id, rev] = f.key.split(':').map(Number)
          if (await run(() => api.schedule({ content_id: id, rev, scheduled_at: zonedToIso(f.at, tz), destinations: f.dest }), 'Scheduled')) { await refresh(); onClose() }
        }}>
          <Field label="What"><select className="select" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} required>
            <option value="" disabled>Choose…</option>{choices.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
          <Field label={`When (${tz})`}><input className="input" type="datetime-local" value={f.at} onChange={(e) => setF({ ...f, at: e.target.value })} required /></Field>
          <div className="stack-s"><span className="eyebrow">Where</span>
            {channels.length === 0 ? <p className="muted">Add a channel first.</p> : channels.map((c) => (
              <label className="check" key={c.id}>
                <input type="checkbox" checked={f.dest.includes(c.id)} onChange={(e) => setF({ ...f, dest: e.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) })} />
                {c.name}{c.status !== 'connected' && <span className="faint">login not checked</span>}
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
