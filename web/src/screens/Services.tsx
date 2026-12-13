import { useState } from 'react'
import { AssignmentButton } from '../workspace/Team'
import { getTemplates, Planning, type Template } from '../workspace/Planning'
import { RecordingUpload } from './RecordingUpload'
import { prepared, SlotDetails } from './SlotDetails'
import { api, call, can, type AirDefaults, type Content, type Cadence, type PlanLine, type PostPlan, type ScheduleKind, type Series, type Slot } from '../api'
import { useStore } from '../store'
import { clockLabel } from '../design/standins'
import { ChannelTag, Empty, Field, Icon, Notice, Pill, Sheet, Skeleton, dateShort, dayKey, timeOf, useDo, useLoad, useToast, type Tone } from '../ui'

export const CADENCE_OPTIONS: [Cadence, string][] = [['off', 'No, not recorded'], ['week1', 'Yes, air it a week later'], ['week2', 'Yes, air it two weeks later'], ['week3', 'Yes, air it three weeks later'], ['hold', 'Yes, hold it and ask me']]
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const KIND: Record<ScheduleKind, string> = { service: 'Service', study: 'Study', special: 'Special' }
const SLOT: Record<Slot['status'], { tone: Tone; label: string }> = {
  open: { tone: 'warn', label: 'Needs a recording' }, filled: { tone: 'ok', label: 'Scheduled' }, skipped: { tone: '', label: 'Skipped' }, missed: { tone: 'bad', label: 'Missed' },
}

/** "11:00" as the clock reads it on a phone: 11:00 AM. */
const clock = (hhmm: string) => {
  const [h, m] = hhmm.split(':').map(Number)
  return `${h % 12 || 12}:${String(m).padStart(2, '0')} ${h < 12 ? 'AM' : 'PM'}`
}

/** Plan individual services before a recording exists. Prepared words stay with the date. */
export function OpenSlot({ s, x, reload, compact }: { s: Series; x: Slot; reload: () => Promise<void>; compact?: boolean }) {
  const { me, refresh, go } = useStore()
  const [choosing, setChoosing] = useState<{ s: Series; x: Slot } | null>(null)
  const [editing, setEditing] = useState<Slot | null>(null)
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const toast = useToast()
  const edit = can(me, 'schedule.edit')
  const close = () => { setEditing(null); setChoosing(null); void reload() }
  return (
    <>
      <div className="row slot-row">
        <div className="row-main">
          <div className="slot-info">
            <span className="faint">{timeOf(x.scheduled_at, tz)}</span>
            <Pill tone={x.chosen ? 'gold' : ''}>{x.chosen ? 'Awaiting approval' : prepared(x) || s.one_date ? 'Details ready' : 'Open'}</Pill>
          </div>
          <span className="slot-title">{x.chosen?.title || x.default_title || s.name}</span>
          <span className="faint">{x.default_title && x.default_title !== s.name ? s.name : KIND[s.kind]}{x.speaker ? `, ${x.speaker}` : ''}</span>
          {!x.chosen && x.description && (prepared(x) || s.one_date) && <span className="slot-excerpt muted">{x.description}</span>}
        </div>
        <div className="slot-actions">
          {x.chosen && <button type="button" className="btn sm primary" onClick={() => go('service', { content: x.chosen!.content_id })}>Open service</button>}
          {edit && <>
            {!x.chosen && <button className="btn sm" disabled={busy} onClick={() => setEditing(x)}><Icon name="edit" size={16} />{prepared(x) || s.one_date ? 'Edit details' : 'Add details'}</button>}
            <button className={`btn sm${x.chosen ? '' : ' primary'}`} disabled={busy} onClick={() => setChoosing({ s, x })}><Icon name="video" size={16} />{x.chosen ? 'Change video' : 'Choose a video'}</button>
            {!compact && <AssignmentButton compact target={{ slot: x }} />}
            {!compact && <button className="btn sm quiet" disabled={busy} onClick={() => void run(async () => {
              await api.skipSlot(x.id); await refresh(); await reload()
              toast('Date skipped', undefined, { label: 'Undo', run: async () => { await api.reopenSlot(x.id); await refresh(); await reload() } })
            })}>Skip this date</button>}
          </>}
        </div>
      </div>
      {editing && <SlotDetails series={s} slot={editing} onClose={close} onSaved={close} />}
      {choosing && <ChooseVideo s={choosing.s} x={choosing.x} onClose={close} onDone={async () => { setChoosing(null); await refresh(); await reload() }} />}
    </>
  )
}

/** An open date › Choose a video: a service video already in Posts, or a video from the library made into one.
 *  Approved, it goes on the calendar at once; not yet, the date is kept for it until an Admin approves it. */
function ChooseVideo({ s, x, onClose, onDone }: { s: Series; x: Slot; onClose: () => void; onDone: () => Promise<void> }) {
  const { me, content, entries } = useStore()
  const tz = me.org.timezone
  const { busy: saving, run } = useDo()
  const [uploading, setUploading] = useState(false)
  const busy = uploading || saving
  const lib = useLoad(() => api.library())
  const placed = (id: number) => entries.some((e) => e.content_id === id && e.status !== 'cancelled')
  const services = content.filter((c) => c.kind === 'broadcast' && !!c.media_id && !c.archived_at && !placed(c.id))
  const used = new Set(content.filter((c) => c.kind === 'broadcast' && !c.archived_at).map((c) => c.media_id))
  const videos = (lib.data ?? []).filter((m) => m.parent_id === null && !m.offloaded && !used.has(m.id) && (m.kind === 'recording' || m.content_type.startsWith('video/')))
  const when = `${dateShort(x.scheduled_at, tz)}, ${timeOf(x.scheduled_at, tz)}`
  const [selected, setSelected] = useState<Content | null>(null)
  const toast = useToast()
  const title = x.prefill_title || (s.one_date ? x.default_title : null)
  const description = x.prefill_description || (s.one_date ? x.description : null)
  const use = (c: Content, apply_details = false) => run(async () => {
    const result = await api.useSlot(x.id, c.id, { expected_rev: c.latest_rev, expected_key: x.details_key, apply_details })
    toast(result.status === 'filled' ? `On the calendar for ${when}` : `Kept for ${when}. Open the service to check approval.`)
    await onDone()
  })
  const attach = (mediaId: number) => run(async () => {
    const draft = await api.useAsService(mediaId, x.id, x.details_key)
    if (!draft.created) throw new Error('This video already has a service. Reopen the date and choose that service.')
    await onDone()
  }, `Draft ready for ${when}. Open the service to review it.`)
  if (selected) {
    const current = selected.revisions[selected.revisions.length - 1]
    return (
      <Sheet title="Which words?" eyebrow={when} onClose={onClose}>
        <p className="muted">Choose what viewers will see. Using different words creates a draft for an Admin to approve.</p>
        <div className="stack-s">
          <span className="eyebrow">Prepared for this date</span>
          <b>{title || selected.title}</b><p className="review-body">{description || current.body || 'No description'}</p>
          <div><button className="btn primary" disabled={busy} onClick={() => void use(selected, true)}>Use prepared words</button></div>
        </div>
        <div className="stack-s">
          <span className="eyebrow">On the video</span>
          <b>{selected.title}</b><p className="review-body">{current.body || 'No description'}</p>
          <div><button className="btn" disabled={busy} onClick={() => void use(selected)}>Keep video words</button></div>
          {current.approved && <p className="faint">Keeping these approved words puts the video on the calendar right away.</p>}
        </div>
        <div><button className="btn quiet" disabled={busy} onClick={() => setSelected(null)}>Back to videos</button></div>
      </Sheet>
    )
  }
  return (
    <Sheet title="Choose a video" eyebrow={`${x.default_title || s.name} · ${when}`} onClose={onClose}>
      <p className="muted">Approved videos can go on the calendar right away. A draft keeps this date until an Admin approves it.</p>
      {(title || description) && <Notice>New drafts start with this date’s details. If a video already has different words, you’ll choose which to keep.</Notice>}
      <RecordingUpload busy={busy} onBusy={setUploading} onUploaded={attach} />
      <div className="stack-s">
        <span className="eyebrow">Service videos</span>
        {services.length === 0 ? <p className="faint">None waiting. Pick a video from the library below.</p> : (
          <div className="list">
            {services.map((c) => {
              const ok = c.latest_approved_rev === c.latest_rev
              return (
                <button key={c.id} className="row" disabled={busy} onClick={() => {
                  if ((title && title !== c.title) || (description && description !== c.revisions[c.revisions.length - 1].body)) setSelected(c)
                  else void use(c)
                }}>
                  <span className="row-main"><span className="row-title">{c.title}</span><span className="faint">{c.series_id === s.id && c.airs?.state === 'waiting' && c.airs.slot_id !== x.id ? `Was going on ${dateShort(c.airs.at, tz)}` : 'Service video'}</span></span>
                  <Pill tone={ok ? 'ok' : 'warn'}>{ok ? 'Approved' : 'Needs approval'}</Pill>
                </button>
              )
            })}
          </div>
        )}
      </div>
      <div className="stack-s">
        <span className="eyebrow">From the library</span>
        {!lib.data ? <Skeleton rows={2} /> : videos.length === 0 ? <p className="faint">No other videos in the library.</p> : (
          <div className="list">
            {videos.map((m) => (
              <button key={m.id} className="row" disabled={busy} onClick={() => void attach(m.id)}>
                <span className="row-main"><span className="row-title">{m.title}</span><span className="faint">Makes a service draft for this date</span></span>
                <Icon name="plus" size={18} />
              </button>
            ))}
          </div>
        )}
      </div>
    </Sheet>
  )
}

/** Schedules: every service, study or special that fills the calendar with prefilled slots. */
export function SchedulesPanel({ list }: { list: ReturnType<typeof useLoad<Series[]>> }) {
  const { me } = useStore()
  const [form, setForm] = useState<Series | 'new' | null>(null)
  const ch = me.org.church
  const edit = can(me, 'schedule.edit')
  const reload = () => void list.reload()
  return (
    <>
      <p className="muted">A schedule puts its coming dates on the calendar with the details already filled in. Open a date to change what is different that week. Nothing goes live unless an Admin approved it.</p>
      {!list.data ? <Skeleton rows={2} /> : (
        <>
          {list.data.length === 0 && <Empty icon="calendar" title="No schedule yet">Add one for your usual service ({DAYS[ch.service_day]} at {clockLabel(ch.service_time)} is what Church details says now) and its coming dates appear on the calendar.</Empty>}
          {list.data.map((s) => <SeriesBlock key={s.id} s={s} edit={edit} onEdit={() => setForm(s)} onChanged={reload} />)}
          {edit && <div><button className="btn primary" onClick={() => setForm('new')}><Icon name="plus" size={18} />New schedule</button></div>}
        </>
      )}
      {form && (
        <Sheet title={form === 'new' ? 'New schedule' : 'Change schedule'} eyebrow="Schedules" onClose={() => setForm(null)}>
          <SeriesForm series={form === 'new' ? null : form} onDone={() => { setForm(null); reload() }} />
        </Sheet>
      )}
    </>
  )
}

function SeriesBlock({ s, edit, onEdit, onChanged }: { s: Series; edit: boolean; onEdit: () => void; onChanged: () => void }) {
  const { me, channels, content, refresh, go } = useStore()
  const [editing, setEditing] = useState<Slot | null>(null)
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const toast = useToast()
  const [confirm, setConfirm] = useState(false)
  const [planning, setPlanning] = useState(false)
  const act = (fn: () => Promise<unknown>, msg: string) => run(async () => { await fn(); await refresh(); onChanged() }, msg)
  const tagged = content.filter((c) => s.tagged.includes(c.id))
  const waiting = tagged.filter((c) => !c.revisions[c.revisions.length - 1].approved).length
  return (
    <section className="stack">
      <div className="cluster" style={{ justifyContent: 'space-between' }}>
        <div className="stack-s">
          <h3 className="h-card">{s.name} <Pill>{KIND[s.kind]}</Pill></h3>
          <span className="muted">{s.one_date ? `${dateShort(`${s.one_date}T12:00:00Z`, 'UTC')}, one date only` : `Every ${DAYS[s.weekday]}`} at {clock(s.time)} · {s.privacy[0].toUpperCase() + s.privacy.slice(1)}{s.active ? '' : ' · paused'}</span>
          {(s.default_title || s.default_speaker) && <span className="faint">{[s.default_title, s.default_speaker].filter(Boolean).join(' · ')}</span>}
        </div>
        {edit && <button className="btn sm" onClick={onEdit}><Icon name="edit" size={16} />Change</button>}
      </div>
      <span className="cluster">{s.destinations.length
        ? s.destinations.map((id) => <ChannelTag key={id} provider={channels.find((c) => c.id === id)?.provider} name={channels.find((c) => c.id === id)?.name ?? `Channel ${id}`} />)
        : <span className="faint">No channel yet</span>}</span>
      <p className="faint">{tagged.length ? `${tagged.length} live broadcast${tagged.length === 1 ? '' : 's'} tagged${waiting ? `, ${waiting} waiting for approval` : ''}.` : 'No live broadcast is tagged for it yet. Open a live broadcast in Content and choose this service.'}</p>
      {edit && <Planning schedule={s} reload={onChanged} />}
      <PlanSummary s={s} edit={edit} onOpen={() => setPlanning(true)} />
      {editing && <SlotDetails series={s} slot={editing} onClose={() => { setEditing(null); onChanged() }} onSaved={() => { setEditing(null); onChanged() }} />}
      {planning && <Sheet title={`Posts after ${s.name}`} eyebrow="Post plan" onClose={() => setPlanning(false)}><PostPlanForm s={s} onDone={() => { setPlanning(false); onChanged() }} /></Sheet>}
      <div className="list">
        {s.slots.length === 0 && <p className="muted pad-s">No coming dates{s.active ? '' : ' while it is paused'}.</p>}
        {s.slots.map((x) => (
          <div className="row slot-row" key={x.id}>
            <span className="row-main">
              <span className="row-title">{dateShort(x.scheduled_at, tz)} at {timeOf(x.scheduled_at, tz)}</span>
              <span className="faint">{x.title ?? x.chosen?.title ?? x.default_title ?? x.note ?? ''}{x.speaker && !x.title ? `, ${x.speaker}` : ''}</span>
            </span>
            <Pill tone={SLOT[x.status].tone}>{x.chosen ? 'Awaiting approval' : SLOT[x.status].label}</Pill>
            {x.chosen && <button className="btn sm" onClick={() => go('service', { content: x.chosen!.content_id })}>Open service</button>}
            {edit && x.status === 'open' && !x.chosen && <button className="btn sm" disabled={busy} onClick={() => setEditing(x)}>{prepared(x) || s.one_date ? 'Edit details' : 'Add details'}</button>}
            {edit && x.status === 'open' && <button className="btn sm" disabled={busy} onClick={() => void act(() => api.skipSlot(x.id), 'Skipped')}>Skip this date</button>}
            {edit && (x.status === 'skipped' || x.status === 'missed') && s.active && <button className="btn sm" disabled={busy} onClick={() => void act(() => api.reopenSlot(x.id), 'Reopened')}>Reopen</button>}
          </div>
        ))}
      </div>
      {edit && (confirm
        ? <div className="stack-s">
            <Notice tone="warn">Its empty dates leave the calendar and its tagged broadcasts are untagged. Services it already scheduled stay. You can undo this for 30 days in Settings › Recently removed.</Notice>
            <div className="cluster"><button className="btn danger" disabled={busy} onClick={() => void run(async () => { await api.removeSeries(s.id); await refresh(); onChanged(); toast(`${s.name} removed`, undefined, { label: 'Undo', run: async () => { await api.restoreFromBin('schedule', s.id); await refresh(); onChanged() } }) })}>Yes, remove it</button><button className="btn" onClick={() => setConfirm(false)}>Keep it</button></div>
          </div>
        : <div className="cluster">
            <button className="btn" disabled={busy} onClick={() => void act(() => api.changeSeries(s.id, { active: !s.active }), s.active ? 'Paused' : 'Resumed')}>{s.active ? 'Pause' : 'Resume'}</button>
            <button className="btn quiet danger" onClick={() => setConfirm(true)}>Remove</button>
          </div>)}
    </section>
  )
}

const PURPOSE: Record<PlanLine['purpose'], string> = { video: 'Video title and description', clip: 'Clip caption', notes: 'Study notes', quote: 'Quote post', reminder: 'Midweek reminder' }

function PlanSummary({ s, edit, onOpen }: { s: Series; edit: boolean; onOpen: () => void }) {
  const plan = s.post_plan
  const n = plan?.lines.length ?? 0
  return (
    <div className="cluster" style={{ justifyContent: 'space-between' }}>
      <span className="faint">{!plan || !n ? 'No posts are drafted after it airs.' : plan.enabled ? `After it airs: ${n} draft${n === 1 ? '' : 's'} for an Admin to approve.` : 'Post plan is paused.'}</span>
      {edit && <button className="btn sm" onClick={onOpen}>{n ? 'Posts after it airs' : 'Plan posts'}</button>}
    </div>
  )
}

/** What to write after each service of a schedule airs. It only makes drafts: an Admin approves each one. */
function PostPlanForm({ s, onDone }: { s: Series; onDone: () => void }) {
  const { me, channels: all, refresh } = useStore()
  const channels = all.filter((c) => !c.removed)
  const { busy, run } = useDo()
  const [enabled, setEnabled] = useState(s.post_plan?.enabled ?? true)
  const [lines, setLines] = useState<PlanLine[]>(s.post_plan?.lines ?? [])
  const set = (i: number, p: Partial<PlanLine>) => setLines(lines.map((l, j) => (j === i ? { ...l, ...p } : l)))
  const save = async (plan: PostPlan, msg: string) => { if (await run(() => api.setPostPlan(s.id, plan), msg)) { await refresh(); onDone() } }
  return (
    <div className="stack">
      <p className="muted">When a service of this schedule has aired, urPost writes a transcript and drafts the posts below in your brand voice. Each draft waits for an Admin to approve it, and the day and time are only a suggestion. Times are {me.org.timezone}.</p>
      {lines.length === 0 && <p className="faint">No lines yet. Add what you want written.</p>}
      {lines.map((l, i) => (
        <section className="stack-s" key={i}>
          <div className="cluster">
            <select className="select" aria-label="What to write" value={l.purpose} onChange={(e) => set(i, { purpose: e.target.value as PlanLine['purpose'] })}>{(Object.keys(PURPOSE) as PlanLine['purpose'][]).map((k) => <option key={k} value={k}>{PURPOSE[k]}</option>)}</select>
            <select className="select" aria-label="Day" value={l.weekday} onChange={(e) => set(i, { weekday: Number(e.target.value) })}>{DAYS.map((d, j) => <option key={d} value={j}>{d}</option>)}</select>
            <input className="input" type="time" aria-label="Time" value={l.time} onChange={(e) => set(i, { time: e.target.value })} required />
            <button type="button" className="btn quiet danger sm" onClick={() => setLines(lines.filter((_, j) => j !== i))}>Remove</button>
          </div>
          <span className="cluster">{channels.map((c) => (
            <label className="check" key={c.id}>
              <input type="checkbox" checked={l.channels.includes(c.id)} onChange={(e) => set(i, { channels: e.target.checked ? [...l.channels, c.id] : l.channels.filter((x) => x !== c.id) })} />
              <ChannelTag provider={c.provider} name={c.name} label />
            </label>
          ))}</span>
        </section>
      ))}
      <div><button type="button" className="btn" onClick={() => setLines([...lines, { purpose: 'clip', weekday: 6, time: '12:00', channels: [] }])}><Icon name="plus" size={16} />Add a line</button></div>
      {lines.some((l) => l.purpose === 'clip' || l.purpose === 'quote') && <p className="faint">Each clip or quote line takes the next best moment the AI finds. Extra ones stay as drafts without a suggested day.</p>}
      {lines.some((l) => l.purpose === 'reminder') && <p className="faint">A reminder invites people to the schedule's next date and time, so it never has to guess them.</p>}
      <label className="check"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />Write these after each service airs</label>
      <div className="cluster">
        <button className="btn primary" disabled={busy || lines.some((l) => !l.time)} onClick={() => void save({ enabled, lines }, lines.length ? 'Post plan saved' : 'Post plan cleared')}>Save plan</button>
        <button type="button" className="btn" onClick={onDone}>Cancel</button>
      </div>
    </div>
  )
}

export function SeriesForm({ series, onDone, quick = false }: { series: Series | null; onDone: () => void; quick?: boolean }) {
  const { me, channels: all, refresh } = useStore()
  const providers = useLoad(() => api.providers())
  const live = new Set((providers.data ?? []).filter((p) => p.live).map((p) => p.key))
  const channels = all.filter((c) => !c.removed && live.has(c.provider))
  const { busy, run } = useDo()
  const [f, setF] = useState({ kind: (series?.kind ?? 'service') as ScheduleKind, oneDate: series?.one_date ?? '', repeat: !quick && !series?.one_date, title: series?.default_title ?? '', speaker: series?.default_speaker ?? '', desc: series?.default_description ?? '', name: series?.name ?? '', weekday: series?.weekday ?? me.org.church.service_day, time: series?.time ?? me.org.church.service_time, privacy: (series?.privacy ?? me.org.church.default_privacy) as string, dest: series?.destinations ?? ([] as number[]), cadence: (series?.recording_cadence ?? 'off') as Cadence, look: series?.look_design_id ?? null as number | null })
  const templates = useLoad(() => series ? Promise.resolve([]) : getTemplates())
  const [template, setTemplate] = useState<Template | null>(null)
  const [remove, setRemove] = useState(false)
  const [follow, setFollow] = useState(true)
  const [air, setAir] = useState<AirDefaults>(series?.air_defaults ?? { intro: null, closing: null })
  const choose = (id: number) => {
    const t = templates.data?.find(t => t.id === id)
    setRemove(false)
    setTemplate(t ?? null)
    if (!t) { setFollow(false); return }
    setFollow(true)
    setF({ ...f, name: t.name, kind: t.kind, title: t.default_title ?? '', speaker: t.default_speaker ?? '',
      desc: t.default_description ?? '', weekday: t.weekday, time: t.time, privacy: t.privacy,
      dest: t.destinations, cadence: t.recording_cadence, look: t.look_design_id ?? null })
    setAir(t.air_defaults ?? { intro: null, closing: null })
  }
  const designs = useLoad(() => quick ? Promise.resolve([]) : api.designs())
  const wide = (designs.data ?? []).filter((d) => d.width === 1280 && d.height === 720)
  return (
    <form className="stack" onSubmit={async (e) => {
      e.preventDefault()
      const body = { template_id: template?.id, include_follow_up: follow, air_defaults: air.intro === null && air.closing === null ? null : air, name: quick ? f.title.trim() : f.name, weekday: f.weekday, time: f.time, privacy: f.privacy, destinations: f.dest, kind: f.kind, default_title: f.title.trim(), default_speaker: f.speaker, default_description: f.desc.trim(), recording_cadence: f.cadence, look_design_id: f.look, ...(series ? {} : { one_date: f.repeat ? null : f.oneDate }) }
      if (await run(() => (series ? api.changeSeries(series.id, body) : api.createSeries(body)), series ? 'Saved' : quick ? 'Date saved. Add a recording when it’s ready.' : 'Schedule added')) { await refresh(); onDone() }
    }}>
      {!series && !!templates.data?.length && <div className="stack-s">
        <Field label="Start from a template"><select className="select" value={template?.id ?? ''} onChange={e => choose(Number(e.target.value))}>
          <option value="">Use current fields</option>{templates.data.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}
        </select></Field>
        {template && <>
          <p className="faint">This is a copy. Changes apply to this {quick ? 'date' : 'schedule'} only.</p>
          {template.post_plan && <label className="check"><input type="checkbox" checked={follow} onChange={e => setFollow(e.target.checked)} />Copy follow-up plan ({template.post_plan.lines.length} items{template.post_plan.enabled ? '' : ', paused'})</label>}
          {f.dest.some(id => !channels.some(c => c.id === id)) && <Notice tone="warn">Some channels are no longer available. <button className="link-btn" type="button" onClick={() => setF({ ...f, dest: f.dest.filter(id => channels.some(c => c.id === id)) })}>Remove missing channels</button></Notice>}
          <button type="button" className="link-btn" disabled={busy} onClick={async () => {
            if (!remove) { setRemove(true); return }
            if (await run(() => call<{removed: boolean}>('DELETE', '/api/series/templates/' + template.id), 'Template removed')) { choose(0); void templates.reload() }
          }}>{remove ? 'Confirm template removal' : 'Remove saved template'}</button>
        </>}
      </div>}
      {quick ? <>
        <p className="muted">Set aside one date now and add a recording later in Upcoming. An Admin will review the finished service.</p>
        <Field label="Title"><input className="input" value={f.title} placeholder="What’s the service called?" onChange={(e) => setF({ ...f, title: e.target.value })} maxLength={100} required /></Field>
        <Field label="Description (optional)"><textarea className="textarea" value={f.desc} onChange={(e) => setF({ ...f, desc: e.target.value })} rows={5} maxLength={5000} /></Field>
      </> : <Field label="Name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder={f.kind === 'study' ? me.org.church.study_name : me.org.church.service_name} maxLength={200} required /></Field>}
      <Field label="Type"><select className="select" value={f.kind} onChange={(e) => { const kind = e.target.value as ScheduleKind; const c = me.org.church; setF(series || kind === 'special' ? { ...f, kind } : { ...f, kind, weekday: kind === 'study' ? c.study_day : c.service_day, time: kind === 'study' ? c.study_time : c.service_time }) }}><option value="service">Service</option><option value="study">Study</option><option value="special">Special (a one-off event)</option></select></Field>
      {!quick && !series && <Field label="Repeats"><select className="select" value={f.repeat ? 'weekly' : 'once'} onChange={(e) => setF({ ...f, repeat: e.target.value === 'weekly' })}><option value="weekly">Every week</option><option value="once">One date only</option></select></Field>}
      {f.repeat && !series?.one_date
        ? <Field label="Day"><select className="select" value={f.weekday} onChange={(e) => setF({ ...f, weekday: Number(e.target.value) })}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select></Field>
        : <Field label="Date"><input className="input" type="date" min={dayKey(new Date().toISOString(), me.org.timezone)} value={f.oneDate} disabled={!!series} onChange={(e) => setF({ ...f, oneDate: e.target.value })} required /></Field>}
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
      {quick && !f.dest.length && <p className="faint">You can choose channels later in Schedules. The service needs a channel to air.</p>}
      {!quick && <>
      <Field label="Recorded by the streambox">
        <select className="select" value={f.cadence} onChange={(e) => setF({ ...f, cadence: e.target.value as Cadence })}>{CADENCE_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
      </Field>
      <Field label="Thumbnail look (optional)">
        <select className="select" value={f.look ?? ''} onChange={(e) => setF({ ...f, look: e.target.value ? Number(e.target.value) : null })}>
          <option value="">None: pick each week</option>
          {wide.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </Field>
      <p className="faint">Each week's Build thumbnail starts from this design with that week's title, speaker, date and picture.</p>
      <Field label="Default title (optional)"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} maxLength={200} /></Field>
      <Field label="Speaker (optional)"><input className="input" value={f.speaker} onChange={(e) => setF({ ...f, speaker: e.target.value })} maxLength={200} /></Field>
      <Field label="Description (optional, use {date} and {speaker})"><textarea className="textarea" rows={3} value={f.desc} onChange={(e) => setF({ ...f, desc: e.target.value })} maxLength={5000} /></Field>
      </>}
      {(!quick || template) && <details className="workspace-fold"><summary>Running order · New recordings</summary>
        <div className="stack-s">
          <Field label="Intro"><select className="select" value={air.intro ?? ''} onChange={e => setAir({ ...air, intro: (e.target.value || null) as AirDefaults['intro'] })}>
            <option value="">Church default</option><option value="own">Keep the recording’s intro</option><option value="slot">Use the church intro</option>
          </select></Field>
          <Field label="Closing"><select className="select" value={air.closing === null ? '' : String(air.closing)} onChange={e => setAir({ ...air, closing: e.target.value === '' ? null : e.target.value === 'true' })}>
            <option value="">Church default</option><option value="true">Use the church closing</option><option value="false">End with the recording</option>
          </select></Field>
          <p className="faint">A recording added from a date or Streambox starts with these choices. Check timings, audio and hidden sections for each recording before approval.</p>
        </div>
      </details>}
      {series && !series.one_date && <p className="faint">Changing the day or time remakes empty weeks. Prepared dates stay on their day. A date with a recording keeps its time.</p>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || (quick ? !f.title.trim() : !f.name.trim() || f.dest.length === 0) || (!f.repeat && !f.oneDate)}>{series ? 'Save changes' : quick ? 'Save date' : 'Add schedule'}</button>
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
