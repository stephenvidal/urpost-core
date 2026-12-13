import { useMemo, useRef, useState } from 'react'
import { api, can, type Content, type ReviewCheck, type Series, type Slot } from '../api'
import { useStore } from '../store'
import { RecordingUpload } from './RecordingUpload'
import { ChannelTag, Field, Icon, Pill, Sheet, Skeleton, dateShort, timeOf, useDo, useLoad, useToast, zonedToIso } from '../ui'
import { ThumbnailStudio, thumbnailBuilderAvailable } from './CoverPanel'
import { lastThumbnail } from './Readiness'
import { SeriesForm } from './Services'
import { PreparedWords } from './PreparedWords'
import { FromTranscript } from './FromTranscript'
import { ReviewDecision } from './Review'
import './ScheduleWizard.css'

const STEPS = ['Recording', 'Details', 'Thumbnail', 'Review'] as const
type When = { slot: Slot; series: Series } | { other: true }

/** Schedule a service in four steps: the recording, its title, description and date, a thumbnail, then a look at all
 *  of it. Every change is a new revision of the service; nothing goes live until an Admin approves the newest one
 *  (an Admin can approve here, on the summary they just read). The date is a schedule's open date, or a one-off date
 *  that becomes a one-date schedule, so the normal weekly rules put it on the calendar. */
export function ScheduleWizard({ onClose, onClassic }: { onClose: () => void; onClassic: () => void }) {
  const { me, content, entries, channels, refresh, go } = useStore()
  const tz = me.org.timezone
  const toast = useToast()
  const { busy, run } = useDo()
  const [step, setStep] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [planning, setPlanning] = useState(false)
  const [allDates, setAllDates] = useState(false)
  const typed = useRef({ title: false, desc: false })
  const source = useRef({ title: '', desc: '', autoTitle: false, rev: 0 })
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

  // Open dates on every active schedule, soonest first; the first one is "the next empty date".
  const open = useMemo(() => (series.data ?? []).filter((s) => s.active).flatMap((s) => s.slots.filter((x) => x.status === 'open' && (!x.chosen || x.chosen.content_id === cid)).map((slot) => ({ slot, series: s })))
    .sort((a, b) => a.slot.scheduled_at.localeCompare(b.slot.scheduled_at)), [series.data, cid])
  // Keep the chosen date on screen after collapsing the full list, even for a distant one-off service.
  const pickedDate = when && 'slot' in when ? when : null
  const nearest = open.slice(0, 3)
  const visible = allDates ? open : pickedDate && !nearest.some((o) => o.slot.id === pickedDate.slot.id)
    ? [...nearest.slice(0, 2), pickedDate] : nearest

  const pick = (x: Content) => {
    setCid(x.id)
    const r = x.revisions[x.revisions.length - 1]
    typed.current = { title: false, desc: false }
    source.current = { rev: r.rev, title: r.title || x.title, desc: r.body, autoTitle: !r.approved && r.rev === 1 && (r.author_kind === 'upload' || /\.(mp4|mov|mkv|mp3|m4a|wav)$/i.test(x.title)) && !x.series_id }
    setTitle(source.current.title)
    setDesc(source.current.desc)
    const mine = (series.data ?? []).flatMap((s) => s.slots.map((slot) => ({ slot, series: s }))).find((o) => o.slot.status === 'open' && o.slot.chosen?.content_id === x.id)
    setWhen(mine ?? null)
  }
  const choose = (o: When) => {
    setWhen(o)
    setAllDates(false)
    const base = source.current
    const slot = 'slot' in o ? o.slot : null
    // Switching dates replaces only the previous automatic suggestions, including when leaving for Another day.
    if (!typed.current.title && (base.autoTitle || !base.title.trim())) setTitle(slot?.default_title || base.title)
    if (!typed.current.desc && !base.desc.trim()) setDesc(slot?.description || base.desc)
  }
  const writeTitle = (value: string) => { typed.current.title = true; setTitle(value) }
  const writeDesc = (value: string) => { typed.current.desc = true; setDesc(value) }
  const whenWords = !when ? '' : 'slot' in when ? `${dateShort(when.slot.scheduled_at, tz)} at ${timeOf(when.slot.scheduled_at, tz)} · ${when.series.name}`
    : other.date ? `${dateShort(`${other.date}T12:00:00Z`, 'UTC')} at ${other.time}` : ''
  const whenDest = !when ? [] : 'slot' in when ? when.series.destinations : other.dest
  const whenOk = !!when && ('slot' in when || (!!other.date && !!other.time && other.dest.length > 0))

  /** Title and words saved as the next revision (an unchanged save makes none). */
  const saveWords = async () => {
    if (!c || !last) return
    if (title.trim() === (last.title || c.title) && desc === last.body) {
      source.current.rev = last.rev
      return
    }
    const saved = await api.edit(c.id, desc, { title: title.trim(), expected_rev: source.current.rev })
    source.current.rev = saved.latest_rev
    await refresh()
  }

  const finish = async ({ rev, approve, check }: { rev: number; approve: boolean; check?: ReviewCheck }) => {
    if (!c || !when) return
    let picked: Slot
    if ('slot' in when) picked = when.slot
    else {
      const [y, m, d] = other.date.split('-').map(Number)
      const s = await api.createSeries({ name: title.trim() || c.title, kind: 'special', one_date: other.date, weekday: (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7, time: other.time, privacy: other.privacy, destinations: other.dest, default_title: title.trim() || null, default_description: desc.trim() || null })
      const slot = s.slots.find((x) => x.status === 'open')
      if (!slot) throw new Error('That date is too soon or already past. Pick a later time.')
      picked = slot
      setWhen({ slot, series: s }) // reuse this date on retry, even after a stale review
    }
    const result = await api.useSlot(picked.id, c.id, { expected_key: picked.details_key, expected_rev: rev, approve, ...check })
    await refresh()
    toast(result.status === 'filled' ? `${approve ? 'Approved and scheduled' : 'Scheduled'} for ${whenWords}` : `Date kept for ${whenWords}`)
    onClose()
    go('service', { content: c.id })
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

      {step === 0 && <div><button className="btn" disabled={uploading} onClick={() => setPlanning(true)}><Icon name="calendar" size={18} />Plan without a video</button></div>}
      {step === 0 && <PickRecording cid={cid} onPick={pick} uploading={uploading} onBusy={setUploading} placed={(id) => entries.some((e) => e.content_id === id && e.status !== 'cancelled')} />}

      {step === 1 && c && (
        <div className="stack">
          <div className="stack-s">
            <span className="eyebrow">When</span>
            {!series.data ? <Skeleton rows={2} /> : (
              <div className="wz-dates">
                {visible.map((o) => (
                  <button key={o.slot.id} type="button" className="wz-date" aria-pressed={!!when && 'slot' in when && when.slot.id === o.slot.id} onClick={() => choose(o)}>
                    <b>{dateShort(o.slot.scheduled_at, tz)}</b><span>{timeOf(o.slot.scheduled_at, tz)}</span><span className="faint">{o.slot.default_title || o.series.name}{o.slot.id === open[0]?.slot.id ? ', next open date' : ''}</span>
                  </button>
                ))}
                <button type="button" className="wz-date" aria-pressed={!!when && 'other' in when} onClick={() => choose({ other: true })}><b>Another day</b><span>and time</span><span className="faint">A one-off date</span></button>
              </div>
            )}
            {open.length > 3 && <div><button type="button" className="btn sm quiet" aria-expanded={allDates} onClick={() => setAllDates(!allDates)}>
              {allDates ? 'Show fewer dates' : `All open dates (${open.length})`}
            </button></div>}
            {open.length === 0 && series.data && <span className="faint">No schedule has an open date. Pick another day, or add a weekly schedule in Services › Schedules.</span>}
          </div>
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
          <Field label="Title"><input className="input" value={title} maxLength={100} onChange={(e) => writeTitle(e.target.value)} /></Field>
          <Field label="Description"><textarea className="textarea" rows={6} value={desc} maxLength={5000} onChange={(e) => writeDesc(e.target.value)} /></Field>
          {pickedDate && <PreparedWords key={pickedDate.slot.id} slot={pickedDate.slot} includeDefaults
            title={title} description={desc} onTitle={writeTitle} onDesc={writeDesc} />}
          <FromTranscript key={c.latest_rev} c={c} title={title} description={desc} onTitle={writeTitle} onDesc={writeDesc} />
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

      {step === 3 && c && when && (
        <ReviewDecision live={c} choice={{ label: whenWords, destinations: whenDest, privacy: 'slot' in when ? when.series.privacy : other.privacy }}
          onBack={() => setStep(2)} onConfirm={finish}
          onReload={() => { void series.reload(); setCid(null); setWhen(null); setStep(0) }} />
      )}

      {step < 3 && <div className="wz-foot">
        {step > 0 ? <button className="btn" disabled={busy} onClick={() => setStep(step - 1)}>Back</button> : <button className="btn quiet" disabled={uploading} onClick={onClassic}>Schedule a post or a set time instead</button>}
        {step === 2 && <button className="btn quiet" onClick={() => setStep(3)}>Skip for now</button>}
        <button className="btn primary" disabled={busy || uploading || !c || (step === 1 && (!title.trim() || !whenOk))} onClick={() => void next()}>Continue</button>
      </div>}
    </Sheet>
  )
}

/** Step 1: a service video already in Posts, a library video made into one, or a new upload. */
function PickRecording({ cid, onPick, placed, uploading, onBusy }: { cid: number | null; uploading: boolean; onBusy: (active: boolean) => void; onPick: (c: Content) => void; placed: (id: number) => boolean }) {
  const { me, content, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const lib = useLoad(() => api.library())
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
  return (
    <div className="stack">
      <div className="stack-s">
        <span className="eyebrow">Service videos not on the calendar</span>
        {services.length === 0 ? <p className="faint">None yet. Use a video from the library or upload one.</p> : (
          <div className="list">
            {services.map((c) => {
              const r = c.revisions[c.revisions.length - 1]
              return (
                <button key={c.id} type="button" className="row wz-pick" aria-pressed={cid === c.id} disabled={busy || uploading} onClick={() => onPick(c)}>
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
              <button key={m.id} type="button" className="row" disabled={busy || uploading} onClick={() => void make(m.id)}>
                <Icon name="plus" size={20} />
                <span className="row-main"><span className="row-title">{m.title}</span><span className="faint">Makes a service draft from it</span></span>
              </button>
            ))}
          </div>
        )}
      </div>
      <RecordingUpload busy={busy} onBusy={onBusy} onUploaded={make} allowAudio />
    </div>
  )
}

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
