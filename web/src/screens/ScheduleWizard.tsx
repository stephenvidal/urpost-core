import { useMemo, useRef, useState } from 'react'
import { api, can, type Content, type Series, type Slot } from '../api'
import { useStore } from '../store'
import { sendFile, type Progress } from '../upload'
import { ChannelTag, Field, Icon, Notice, Pill, Sheet, Skeleton, dateShort, timeOf, useDo, useLoad, zonedToIso } from '../ui'
import { ThumbnailStudio, thumbnailBuilderAvailable } from './CoverPanel'
import { lastThumbnail } from './Readiness'
import { SeriesForm } from './Services'
import { FromTranscript } from './FromTranscript'
import './ScheduleWizard.css'

const STEPS = ['Recording', 'Details', 'Thumbnail', 'Review'] as const
const PLACED = ['scheduled', 'held', 'publishing']
type When = { slot: Slot; series: Series } | { other: true }

/** Schedule a service in four steps: the recording, its title, description and date, a thumbnail, then a look at all
 *  of it. Every change is a new revision of the service; nothing goes live until an Admin approves the newest one
 *  (an Admin can approve here, on the summary they just read). The date is a schedule's open date, or a one-off date
 *  that becomes a one-date schedule, so the normal weekly rules put it on the calendar. */
export function ScheduleWizard({ onClose, onClassic }: { onClose: () => void; onClassic: () => void }) {
  const { me, content, entries, channels, refresh, go } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [step, setStep] = useState(0)
  const [planning, setPlanning] = useState(false)
  const typed = useRef({ title: false, desc: false })
  const source = useRef({ title: '', desc: '', autoTitle: false })
  const [cid, setCid] = useState<number | null>(null)
  const c = content.find((x) => x.id === cid) ?? null
  const last = c?.revisions[c.revisions.length - 1]
  const [title, setTitle] = useState('')
  const [desc, setDesc] = useState('')
  const [when, setWhen] = useState<When | null>(null)
  const [other, setOther] = useState({ date: '', time: me.org.church.service_time, privacy: me.org.church.default_privacy as string, dest: [] as number[] })
  const [building, setBuilding] = useState(false)
  const series = useLoad(() => api.series())
  const providers = useLoad(() => api.providers())
  const liveKinds = new Set((providers.data ?? []).filter((p) => p.live).map((p) => p.key))
  const liveChannels = channels.filter((x) => !x.removed && liveKinds.has(x.provider))
  const approver = can(me, 'content.approve')

  // Open dates on every active schedule, soonest first; the first one is "the next empty date".
  const open = useMemo(() => (series.data ?? []).filter((s) => s.active).flatMap((s) => s.slots.filter((x) => x.status === 'open' && (!x.chosen || x.chosen.content_id === cid)).map((slot) => ({ slot, series: s })))
    .sort((a, b) => a.slot.scheduled_at.localeCompare(b.slot.scheduled_at)).slice(0, 8), [series.data, cid])

  const pick = (x: Content) => {
    setCid(x.id)
    const r = x.revisions[x.revisions.length - 1]
    typed.current = { title: false, desc: false }
    source.current = { title: r.title || x.title, desc: r.body, autoTitle: !r.approved && r.rev === 1 && (r.author_kind === 'upload' || /\.(mp4|mov|mkv|mp3|m4a|wav)$/i.test(x.title)) && !x.series_id }
    setTitle(source.current.title)
    setDesc(source.current.desc)
    const mine = (series.data ?? []).flatMap((s) => s.slots.map((slot) => ({ slot, series: s }))).find((o) => o.slot.status === 'open' && o.slot.chosen?.content_id === x.id)
    setWhen(mine ?? null)
  }
  const choose = (o: When) => {
    setWhen(o)
    const base = source.current
    const slot = 'slot' in o ? o.slot : null
    // Switching dates replaces only the previous automatic suggestions, including when leaving for Another day.
    if (!typed.current.title && (base.autoTitle || !base.title.trim())) setTitle(slot?.default_title || base.title)
    if (!typed.current.desc && !base.desc.trim()) setDesc(slot?.description || base.desc)
  }
  const writeTitle = (value: string) => { typed.current.title = true; setTitle(value) }
  const writeDesc = (value: string) => { typed.current.desc = true; setDesc(value) }
  const applyPrepared = (slot: Slot) => {
    if (slot.default_title) writeTitle(slot.default_title)
    if (slot.description) writeDesc(slot.description)
  }

  const whenWords = !when ? '' : 'slot' in when ? `${dateShort(when.slot.scheduled_at, tz)} at ${timeOf(when.slot.scheduled_at, tz)} · ${when.slot.default_title || when.series.name}`
    : other.date ? `${dateShort(`${other.date}T12:00:00Z`, 'UTC')} at ${other.time}` : ''
  const whenDest = !when ? [] : 'slot' in when ? when.series.destinations : other.dest
  const whenOk = !!when && ('slot' in when || (!!other.date && !!other.time && other.dest.length > 0))

  /** Title and words saved as the next revision (an unchanged save makes none). */
  const saveWords = async () => {
    if (!c || !last) return
    if (title.trim() === (last.title || c.title) && desc === last.body) return
    await api.edit(c.id, desc, { title: title.trim() })
    await refresh()
  }

  const finish = async (approve: boolean) => {
    if (!c || !when) return
    let slotId: number
    if ('slot' in when) slotId = when.slot.id
    else {
      const [y, m, d] = other.date.split('-').map(Number)
      const s = await api.createSeries({ name: title.trim() || c.title, kind: 'special', one_date: other.date, weekday: (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7, time: other.time, privacy: other.privacy, destinations: other.dest, default_title: title.trim() || null, default_description: desc.trim() || null })
      const slot = s.slots.find((x) => x.status === 'open')
      if (!slot) throw new Error('That date is too soon or already past. Pick a later time.')
      slotId = slot.id
    }
    const fresh = (await api.content()).find((x) => x.id === c.id)
    const rev = fresh?.revisions[fresh.revisions.length - 1]
    if (approve && rev && rev.rev === last?.rev && !rev.approved) await api.approve(c.id, rev.rev)
    await api.useSlot(slotId, c.id)
    await refresh()
    onClose()
    go('content', { content: c.id })
  }

  const next = async () => {
    if (step === 1 && !(await run(async () => { await saveWords(); return true }))) return
    setStep((s) => Math.min(3, s + 1))
  }

  if (planning) return <Sheet title="Plan a service" eyebrow="One date" onClose={() => setPlanning(false)}>
    <SeriesForm series={null} quick onDone={onClose} />
  </Sheet>

  return (
    <Sheet title="Schedule a service" eyebrow={`Step ${step + 1} of 4 · ${STEPS[step]}`} onClose={onClose}>
      <div className="wz-steps" role="list" aria-label="Steps">{STEPS.map((s, i) => <i key={s} role="listitem" aria-label={`${s}${i < step ? ', done' : i === step ? ', now' : ''}`} className={i <= step ? 'on' : ''} />)}</div>

      {step === 0 && <div><button className="btn" onClick={() => setPlanning(true)}><Icon name="calendar" size={18} />Plan without a video</button></div>}
      {step === 0 && <PickRecording cid={cid} onPick={pick} placed={(id) => entries.some((e) => e.content_id === id && PLACED.includes(e.status))} />}

      {step === 1 && c && (
        <div className="stack">
          <Field label="Title"><input className="input" value={title} maxLength={100} onChange={(e) => writeTitle(e.target.value)} /></Field>
          <Field label="Description"><textarea className="textarea" rows={6} value={desc} maxLength={5000} onChange={(e) => writeDesc(e.target.value)} /></Field>
          <FromTranscript c={c} onTitle={writeTitle} onDesc={writeDesc} />
          <div className="stack-s">
            <span className="eyebrow">When</span>
            {!series.data ? <Skeleton rows={2} /> : (
              <div className="wz-dates">
                {open.map((o, i) => (
                  <button key={o.slot.id} type="button" className="wz-date" aria-pressed={!!when && 'slot' in when && when.slot.id === o.slot.id} onClick={() => choose(o)}>
                    <b>{dateShort(o.slot.scheduled_at, tz)}</b><span>{timeOf(o.slot.scheduled_at, tz)}</span><span className="faint">{o.slot.default_title || o.series.name}{i === 0 ? ', next open date' : ''}</span>
                  </button>
                ))}
                <button type="button" className="wz-date" aria-pressed={!!when && 'other' in when} onClick={() => choose({ other: true })}><b>Another day</b><span>and time</span><span className="faint">A one-off date</span></button>
              </div>
            )}
            {open.length === 0 && series.data && <span className="faint">No schedule has an open date. Pick another day, or add a weekly schedule in Services › Schedules.</span>}
          </div>
          {when && 'slot' in when && ((when.slot.default_title && when.slot.default_title !== title) || (when.slot.description && when.slot.description !== desc)) && (
            <div className="wz-ai">
              <b>Prepared for this date</b>
              {when.slot.default_title && <span>{when.slot.default_title}</span>}
              {when.slot.description && <p className="wz-desc">{when.slot.description}</p>}
              <div><button type="button" className="btn sm" onClick={() => applyPrepared(when.slot)}>Use these words</button></div>
            </div>
          )}
          {when && 'other' in when && (
            <div className="stack">
              <div className="cluster">
                <Field label="Date"><input className="input" type="date" value={other.date} onChange={(e) => setOther({ ...other, date: e.target.value })} /></Field>
                <Field label={`Time (${tz})`}><input className="input" type="time" value={other.time} onChange={(e) => setOther({ ...other, time: e.target.value })} /></Field>
              </div>
              <Field label="Who can watch on YouTube"><select className="select" value={other.privacy} onChange={(e) => setOther({ ...other, privacy: e.target.value })}><option value="public">Public</option><option value="unlisted">Unlisted (a rehearsal)</option><option value="private">Private</option></select></Field>
              <div className="stack-s"><span className="eyebrow">Goes live on</span>
                {liveChannels.length === 0 ? <p className="muted">Add a channel that takes live video first.</p> : liveChannels.map((x) => (
                  <label className="check" key={x.id}><input type="checkbox" checked={other.dest.includes(x.id)} onChange={(e) => setOther({ ...other, dest: e.target.checked ? [...other.dest, x.id] : other.dest.filter((d) => d !== x.id) })} /><ChannelTag provider={x.provider} name={x.name} label /></label>
                ))}
              </div>
              {other.date && other.time && <span className="faint">Saved as a one-date schedule for {zonedToIso(`${other.date}T${other.time}`, tz) ? `${dateShort(zonedToIso(`${other.date}T${other.time}`, tz), tz)} at ${timeOf(zonedToIso(`${other.date}T${other.time}`, tz), tz)}` : 'that time'}, so it shows in Services like any other date.</span>}
            </div>
          )}
          {when && 'slot' in when && <span className="cluster faint">Goes live on {when.series.destinations.length ? when.series.destinations.map((id) => { const x = channels.find((ch) => ch.id === id); return <ChannelTag key={id} provider={x?.provider} name={x?.name ?? `Channel ${id}`} /> }) : 'no channel yet (change the schedule)'} · {when.series.privacy}</span>}
        </div>
      )}

      {step === 2 && c && last && (
        <div className="stack">
          <div className="wz-thumb">{last.thumbnail_id ? <img src={`/api/library/${last.thumbnail_id}/file`} alt="The service's thumbnail" /> : <span className="faint">No thumbnail yet</span>}</div>
          <ThumbChoices c={c} seriesId={when && 'slot' in when ? when.series.id : c.series_id} onBuild={() => setBuilding(true)} />
          {building && <ThumbnailStudio title={title || c.title} seriesId={when && 'slot' in when ? when.series.id : c.series_id} contentId={c.id} mediaId={last.media_id ?? c.media_id}
            date={when && 'slot' in when ? `${dateShort(when.slot.scheduled_at, tz)} · ${timeOf(when.slot.scheduled_at, tz)}` : undefined}
            onClose={() => setBuilding(false)} onAttach={async (id) => { const r = c.revisions[c.revisions.length - 1]; await api.setCovers(c.id, { expected_rev: r.rev, upcoming_mode: 'custom', upcoming_thumbnail_id: id }); await refresh(); setBuilding(false) }} />}
        </div>
      )}

      {step === 3 && c && last && (
        <div className="stack">
          <div className="wz-review">
            {last.thumbnail_id ? <img src={`/api/library/${last.thumbnail_id}/file`} alt="" /> : <div className="wz-nothumb">No thumbnail</div>}
            <div className="stack-s">
              <b className="wz-title">{last.title || c.title}</b>
              <span className="muted">{whenWords || 'No date chosen'}</span>
              <span className="cluster">{whenDest.map((id) => { const x = channels.find((ch) => ch.id === id); return <ChannelTag key={id} provider={x?.provider} name={x?.name ?? `Channel ${id}`} /> })}</span>
            </div>
          </div>
          <p className="wz-desc">{last.body || <span className="faint">No description</span>}</p>
          <div className="list">
            <Check ok={!!(last.media_id ?? c.media_id)} label="Recording" />
            <Check ok={!!(last.title || c.title) && !!last.body.trim()} label="Title and description" />
            <Check ok={!!last.thumbnail_id} label="Thumbnail" hint={last.thumbnail_id ? undefined : 'You can add one later. YouTube shows a frame from the video until then.'} />
            <Check ok={whenOk} label="Date and channels" hint={!whenOk ? 'Go back to Details to pick a date and at least one channel.' : undefined} />
            <Check ok={last.approved} label="Approved by an Admin" hint={last.approved ? undefined : approver ? 'Approve and schedule approves exactly what you see here (revision ' + last.rev + ').' : 'It keeps its date and goes on the calendar the moment an Admin approves it.'} />
          </div>
          {!whenOk && <Notice tone="warn">Pick a date{when && 'other' in when ? ' and a channel' : ''} first.</Notice>}
        </div>
      )}

      <div className="wz-foot">
        {step > 0 ? <button className="btn" disabled={busy} onClick={() => setStep(step - 1)}>Back</button> : <button className="btn quiet" onClick={onClassic}>Schedule a post or a set time instead</button>}
        {step === 2 && <button className="btn quiet" onClick={() => setStep(3)}>Skip for now</button>}
        {step < 3 && <button className="btn primary" disabled={busy || !c || (step === 1 && (!title.trim() || !when))} onClick={() => void next()}>Continue</button>}
        {step === 3 && approver && !last?.approved && <button className="btn primary" disabled={busy || !whenOk} onClick={() => void run(() => finish(true), `Approved and scheduled for ${whenWords}`)}><Icon name="check" size={18} />Approve and schedule</button>}
        {step === 3 && (!approver || last?.approved) && <button className="btn primary" disabled={busy || !whenOk} onClick={() => void run(() => finish(false), last?.approved ? `Scheduled for ${whenWords}` : `Kept for ${whenWords}. It goes on once an Admin approves it`)}>Schedule it</button>}
      </div>
    </Sheet>
  )
}

function Check({ ok, label, hint }: { ok: boolean; label: string; hint?: string }) {
  return (
    <div className="row">
      <Icon name={ok ? 'check' : 'alert'} size={18} />
      <span className="row-main"><span className="row-title">{label}</span>{hint && <span className="faint">{hint}</span>}</span>
      <Pill tone={ok ? 'ok' : 'warn'}>{ok ? 'Done' : 'Not yet'}</Pill>
    </div>
  )
}

/** Step 1: a service video already in Posts, a library video made into one, or a new upload. */
function PickRecording({ cid, onPick, placed }: { cid: number | null; onPick: (c: Content) => void; placed: (id: number) => boolean }) {
  const { me, content, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const lib = useLoad(() => api.library())
  const [p, setP] = useState<Progress | null>(null)
  const [name, setName] = useState('')
  const abort = useRef<AbortController | null>(null)
  const services = content.filter((c) => c.kind === 'broadcast' && !!c.media_id && !c.archived_at && !placed(c.id))
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
  const used = new Set(content.filter((c) => c.kind === 'broadcast').map((c) => c.media_id))
  const videos = (lib.data ?? []).filter((m) => m.parent_id === null && !m.offloaded && !used.has(m.id) && (m.kind === 'recording' || m.content_type.startsWith('video/') || m.content_type.startsWith('audio/'))).slice(0, 6)
  const make = (mediaId: number) => run(async () => {
    const r = await api.useAsService(mediaId)
    await refresh()
    onPick(r)
    return r
  }, 'Made a service draft from it')
  const upload = async (f: File) => {
    setName(f.name); setP({ sent: 0, total: f.size, rate: 0 })
    abort.current = new AbortController()
    try { const m = await sendFile(f, 'recording', setP, abort.current.signal); setP(null); await make(m.id) } catch (e) { setP(null); setName(e instanceof Error ? e.message : String(e)) }
  }
  return (
    <div className="stack">
      <div className="stack-s">
        <span className="eyebrow">Service videos not on the calendar</span>
        {services.length === 0 ? <p className="faint">None yet. Use a video from the library or upload one.</p> : (
          <div className="list">
            {services.map((c) => {
              const r = c.revisions[c.revisions.length - 1]
              return (
                <button key={c.id} type="button" className="row wz-pick" aria-pressed={cid === c.id} disabled={busy} onClick={() => onPick(c)}>
                  <Icon name="video" size={20} />
                  <span className="row-main"><span className="row-title">{r.title || c.title}</span><span className="faint">Added {dateShort(c.created_at, tz)}{c.airs?.state === 'waiting' ? ` · kept for ${dateShort(c.airs.at, tz)}` : ''}</span></span>
                  <Pill tone={r.approved ? 'ok' : 'warn'}>{r.approved ? 'Approved' : 'Draft'}</Pill>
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
              <button key={m.id} type="button" className="row" disabled={busy} onClick={() => void make(m.id)}>
                <Icon name="plus" size={20} />
                <span className="row-main"><span className="row-title">{m.title}</span><span className="faint">Makes a service draft from it</span></span>
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="wz-upload">
        <b>Upload a new recording</b>
        {p ? (
          <>
            <span className="faint">{name} · {Math.round((p.sent / Math.max(1, p.total)) * 100)}%</span>
            <div className="wz-bar"><i style={{ width: `${(p.sent / Math.max(1, p.total)) * 100}%` }} /></div>
            <button type="button" className="btn sm quiet" onClick={() => abort.current?.abort()}>Cancel</button>
          </>
        ) : (
          <>
            <span className="faint">{name || 'It goes up in small pieces, so a big file or a dropped connection is fine.'}</span>
            <label className="btn" style={{ alignSelf: 'flex-start' }}><Icon name="upload" size={18} />Choose a file<input type="file" accept="video/*,audio/*,.mkv,.mov,.mp3,.m4a" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void upload(f); e.target.value = '' }} /></label>
          </>
        )}
      </div>
    </div>
  )
}

/** "Write from the transcript": title ideas and a description from what was said. Shown only; a tap fills the field. */
function ThumbChoices({ c, seriesId, onBuild }: { c: Content; seriesId: number | null; onBuild: () => void }) {
  const { me, content, refresh } = useStore()
  const { busy, run } = useDo()
  const before = lastThumbnail({ ...c, series_id: seriesId }, content)  // the chosen date's schedule, before it is tagged
  const r = c.revisions[c.revisions.length - 1]
  return (
    <div className="cluster">
      {thumbnailBuilderAvailable && can(me, 'library.write') && <button type="button" className="btn primary" onClick={onBuild}><Icon name="spark" size={18} />{r.thumbnail_id ? 'Design another' : 'Auto-design'}</button>}
      {before && before.id !== r.thumbnail_id && <button type="button" className="btn" disabled={busy} onClick={() => void run(async () => { await api.setCovers(c.id, { expected_rev: r.rev, upcoming_mode: 'custom', upcoming_thumbnail_id: before.id }); await refresh() }, 'Thumbnail chosen')}>Use {before.label}</button>}
    </div>
  )
}
