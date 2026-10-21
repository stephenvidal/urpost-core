import { useState } from 'react'
import { api, can, type Series, type Slot } from '../api'
import { useStore } from '../store'
import { ChannelTag, Empty, Field, Icon, Notice, Pill, Sheet, Skeleton, dateShort, timeOf, useDo, useLoad, type Tone } from '../ui'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const SLOT: Record<Slot['status'], { tone: Tone; label: string }> = {
  open: { tone: 'warn', label: 'Needs a recording' }, filled: { tone: 'ok', label: 'Scheduled' }, skipped: { tone: '', label: 'Skipped' }, missed: { tone: 'bad', label: 'Missed' },
}

/** "11:00" as the clock reads it on a phone: 11:00 AM. */
const clock = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`
}

/** The weekly services at the top of the calendar: what each one needs next. */
export function ServicesCard({ onOpen }: { onOpen: () => void }) {
  const { me } = useStore()
  const tz = me.org.timezone
  const list = useLoad(() => api.series())
  const rows = (list.data ?? []).filter((s) => s.active)
  if (!rows.length) return null
  return (
    <div className="list">
      {rows.map((s) => {
        const next = s.slots.find((x) => x.status === 'open' || x.status === 'filled')
        return (
          <button className="row" key={s.id} onClick={onOpen}>
            <span className="row-main">
              <span className="row-title">{s.name}</span>
              <span className="faint">{next ? `Next: ${dateShort(next.scheduled_at, tz)}, ${timeOf(next.scheduled_at, tz)}${next.title ? ` · ${next.title}` : ''}` : 'No coming weeks'}</span>
            </span>
            {next && <Pill tone={SLOT[next.status].tone}>{SLOT[next.status].label}</Pill>}
          </button>
        )
      })}
    </div>
  )
}

export function ServicesSheet({ onClose }: { onClose: () => void }) {
  const { me } = useStore()
  const list = useLoad(() => api.series())
  const [form, setForm] = useState<Series | 'new' | null>(null)
  const edit = can(me, 'schedule.edit')
  const reload = () => void list.reload()
  return (
    <Sheet title="Weekly services" eyebrow="Calendar" onClose={onClose}>
      <p className="muted">A weekly service makes each coming week for you. Tag an approved live broadcast for it, and the oldest tagged recording goes into the next empty week. Nothing goes live unless a person approved it.</p>
      {!list.data ? <Skeleton rows={2} /> : form ? (
        <SeriesForm series={form === 'new' ? null : form} onDone={() => { setForm(null); reload() }} />
      ) : (
        <>
          {list.data.length === 0 && <Empty icon="calendar" title="No weekly service yet">Add one, for example Saturday at 11:00 AM, and its coming weeks appear on the calendar.</Empty>}
          {list.data.map((s) => <SeriesBlock key={s.id} s={s} edit={edit} onEdit={() => setForm(s)} onChanged={reload} />)}
          {edit && <button className="btn primary" onClick={() => setForm('new')}><Icon name="plus" size={18} />New weekly service</button>}
        </>
      )}
    </Sheet>
  )
}

function SeriesBlock({ s, edit, onEdit, onChanged }: { s: Series; edit: boolean; onEdit: () => void; onChanged: () => void }) {
  const { me, channels, content, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const act = (fn: () => Promise<unknown>, msg: string) => run(async () => { await fn(); await refresh(); onChanged() }, msg)
  const tagged = content.filter((c) => s.tagged.includes(c.id))
  const waiting = tagged.filter((c) => !c.revisions[c.revisions.length - 1].approved).length
  return (
    <section className="stack">
      <div className="cluster" style={{ justifyContent: 'space-between' }}>
        <div className="stack-s">
          <h3 className="h3">{s.name}</h3>
          <span className="muted">{DAYS[s.weekday]}s at {clock(s.time)} · {s.privacy[0].toUpperCase() + s.privacy.slice(1)}{s.active ? '' : ' · paused'}</span>
        </div>
        {edit && <button className="btn sm" onClick={onEdit}><Icon name="edit" size={16} />Change</button>}
      </div>
      <span className="cluster">{s.destinations.length
        ? s.destinations.map((id) => <ChannelTag key={id} provider={channels.find((c) => c.id === id)?.provider} name={channels.find((c) => c.id === id)?.name ?? `Channel ${id}`} />)
        : <span className="faint">No channel yet</span>}</span>
      <p className="faint">{tagged.length ? `${tagged.length} live broadcast${tagged.length === 1 ? '' : 's'} tagged${waiting ? `, ${waiting} waiting for approval` : ''}.` : 'No live broadcast is tagged for it yet. Open a live broadcast in Content and choose this service.'}</p>
      <div className="list">
        {s.slots.length === 0 && <p className="muted" style={{ padding: 12 }}>No coming weeks{s.active ? '' : ' while it is paused'}.</p>}
        {s.slots.map((x) => (
          <div className="row" key={x.id}>
            <span className="row-main">
              <span className="row-title">{dateShort(x.scheduled_at, tz)}, {timeOf(x.scheduled_at, tz)}</span>
              <span className="faint">{x.title ?? x.note ?? ''}</span>
            </span>
            <Pill tone={SLOT[x.status].tone}>{SLOT[x.status].label}</Pill>
            {edit && x.status === 'open' && <button className="btn sm" disabled={busy} onClick={() => void act(() => api.skipSlot(x.id), 'Skipped')}>Skip</button>}
            {edit && (x.status === 'skipped' || x.status === 'missed') && s.active && <button className="btn sm" disabled={busy} onClick={() => void act(() => api.reopenSlot(x.id), 'Reopened')}>Reopen</button>}
          </div>
        ))}
      </div>
      {edit && (confirm
        ? <div className="stack-s">
            <Notice tone="warn">Its empty weeks are dropped and its tagged broadcasts are untagged. What it already scheduled stays on the calendar.</Notice>
            <div className="cluster"><button className="btn danger" disabled={busy} onClick={() => void act(() => api.removeSeries(s.id), 'Removed')}>Yes, remove it</button><button className="btn" onClick={() => setConfirm(false)}>Keep it</button></div>
          </div>
        : <div className="cluster">
            <button className="btn" disabled={busy} onClick={() => void act(() => api.changeSeries(s.id, { active: !s.active }), s.active ? 'Paused' : 'Resumed')}>{s.active ? 'Pause' : 'Resume'}</button>
            <button className="btn quiet danger" onClick={() => setConfirm(true)}>Remove</button>
          </div>)}
    </section>
  )
}

function SeriesForm({ series, onDone }: { series: Series | null; onDone: () => void }) {
  const { me, channels: all, refresh } = useStore()
  const providers = useLoad(() => api.providers())
  const live = new Set((providers.data ?? []).filter((p) => p.live).map((p) => p.key))
  const channels = all.filter((c) => !c.removed && live.has(c.provider))
  const { busy, run } = useDo()
  const [f, setF] = useState({ name: series?.name ?? '', weekday: series?.weekday ?? 5, time: series?.time ?? '11:00', privacy: (series?.privacy ?? 'public') as string, dest: series?.destinations ?? ([] as number[]) })
  return (
    <form className="stack" onSubmit={async (e) => {
      e.preventDefault()
      const body = { name: f.name, weekday: f.weekday, time: f.time, privacy: f.privacy, destinations: f.dest }
      if (await run(() => (series ? api.changeSeries(series.id, body) : api.createSeries(body)), series ? 'Saved' : 'Weekly service added')) { await refresh(); onDone() }
    }}>
      <Field label="Name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="Saturday service" maxLength={200} required /></Field>
      <Field label="Day"><select className="select" value={f.weekday} onChange={(e) => setF({ ...f, weekday: Number(e.target.value) })}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>
      <Field label={`Time (${me.org.timezone})`}><input className="input" type="time" value={f.time} onChange={(e) => setF({ ...f, time: e.target.value })} required /></Field>
      <Field label="Who can watch on YouTube"><select className="select" value={f.privacy} onChange={(e) => setF({ ...f, privacy: e.target.value })}><option value="public">Public</option><option value="unlisted">Unlisted (a rehearsal)</option><option value="private">Private</option></select></Field>
      <div className="stack-s"><span className="eyebrow">Where</span>
        {channels.length === 0 ? <p className="muted">Add a channel that takes live video first.</p> : channels.map((c) => (
          <label className="check" key={c.id}>
            <input type="checkbox" checked={f.dest.includes(c.id)} onChange={(e) => setF({ ...f, dest: e.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) })} />
            <ChannelTag provider={c.provider} name={c.name} label />{c.status !== 'connected' && <span className="faint">login not checked</span>}
          </label>
        ))}
      </div>
      {series && <p className="faint">Changing the day or time remakes the empty coming weeks. Weeks that already have a recording keep their time; change those in the calendar.</p>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || !f.name.trim() || f.dest.length === 0}>{series ? 'Save changes' : 'Add weekly service'}</button>
        <button type="button" className="btn" onClick={onDone}>Cancel</button>
      </div>
    </form>
  )
}

/** On a live broadcast: which weekly service it is meant for. */
export function SeriesTag({ contentId, seriesId }: { contentId: number; seriesId: number | null }) {
  const { me, refresh } = useStore()
  const list = useLoad(() => api.series())
  const { busy, run } = useDo()
  const rows = list.data ?? []
  if (!can(me, 'schedule.edit') || (!rows.length && seriesId === null)) return null
  return (
    <Field label="Meant for a weekly service">
      <select className="select" value={seriesId ?? ''} disabled={busy} onChange={(e) => void run(async () => { await api.tagSeries(contentId, e.target.value ? Number(e.target.value) : null); await refresh() }, e.target.value ? 'Tagged. Once it is approved it goes into the next empty week' : 'Untagged')}>
        <option value="">None</option>
        {rows.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
      </select>
    </Field>
  )
}
