import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type AirsChange, type Blackout, type Content, type ServiceAirs } from '../api'
import { useStore } from '../store'
import { Card, Field, Icon, Notice, Pill, Skeleton, useDo, useLoad } from '../ui'
import { clockAt, secondsOf } from './Blackouts'
import { CinematicPanel } from './Content'
import { RecordingPanel } from './ReplaceRecording'

type V = Extract<ServiceAirs, { possible: true }>

/** Where each piece sits in the running order, in seconds of what airs (program time). */
type Seg = { role: 'intro' | 'main' | 'closing'; from: number; to: number; inpoint: number; image: boolean; media_id: number }

function segments(v: V): Seg[] {
  const out: Seg[] = []
  let at = 0
  for (const p of v.parts) {
    out.push({ role: p.role, from: at, to: at + p.seconds, inpoint: p.inpoint, image: p.image, media_id: p.media_id })
    at += p.seconds
  }
  return out
}

/** Program time → which piece, and (for the service) the time in its video. */
function locate(segs: Seg[], t: number) {
  const s = segs.find((x) => t < x.to) ?? segs[segs.length - 1]
  return { seg: s, local: s ? s.inpoint + Math.max(0, t - s.from) : 0 }
}

/** The Service page's What airs tab: everything viewers see, in the order it plays, as one revision to approve.
 *  The only thing that skips approval is "Hide something now", which can only hide. */
export function WhatAirsEditor({ c, onReview }: { c: Content; onReview: () => void }) {
  const { refresh } = useStore()
  const st = useLoad(() => api.serviceAirs(c.id))
  const { busy, run } = useDo()
  const seekTo = useRef<(sourceS: number) => void>(() => undefined)
  const sourceNow = useRef<() => number>(() => 0)
  const last = c.revisions[c.revisions.length - 1]
  useEffect(() => { void st.reload() }, [last.rev, last.approved])  // eslint-disable-line react-hooks/exhaustive-deps
  const v = st.data
  if (!v) return <Skeleton rows={3} />
  if (!v.possible) {
    return (
      <>
        {v.sound_only && <Notice>This recording has sound only. It airs as its cinematic version once that is made and approved.</Notice>}
        <Card><CinematicPanel c={c} /></Card>
      </>
    )
  }
  const edit = v.can_edit && !c.archived_at
  const save = (patch: AirsChange, msg: string) => run(async () => {
    const r = await api.saveServiceAirs(c.id, { ...patch, expected_rev: v.rev })
    await Promise.all([st.reload(), refresh()])
    return r
  }, msg)
  const tools = { v, edit, busy, save, seek: (s: number) => seekTo.current(s), now: () => sourceNow.current() }
  return (
    <>
      <ApprovalBar v={v} onReview={onReview} />
      <Card title="Preview" help="service.airs">
        <Preview v={v} onSeekReady={(fn) => { seekTo.current = fn }} onSource={(fn) => { sourceNow.current = fn }} />
      </Card>
      <Card title="The video"><div className="stack">
        {edit && <RecordingPanel key={last.rev} c={c} />}
        <CinematicPanel c={c} />
      </div></Card>
      <Card title="Start and end"><StartEnd {...tools} /></Card>
      <Card title="Blackouts"><Blackouts {...tools} /></Card>
      <Card title="Hide something now"><Hides v={v} busy={busy} run={run} reload={st.reload} contentId={c.id} now={tools.now} /></Card>
    </>
  )
}

function ApprovalBar({ v, onReview }: { v: V; onReview: () => void }) {
  const what = v.changes.length ? v.changes.join(', ') : ''
  return (
    <section className="stack-s" data-testid="airs-approval">
      {v.on_air && <Notice tone="warn">On air now with the running order it started with. Changes here apply to the next time it airs.</Notice>}
      {v.approved ? (
        <div className="cluster"><Pill tone="ok">Revision {v.rev} approved</Pill><span className="faint">This is what airs.</span></div>
      ) : (
        <Notice tone="warn">
          <span className="stack-s">
            <span><b>Revision {v.rev} waits for approval</b>{what ? ` (changed: ${what})` : ''}.{' '}
              {v.airing_rev ? `Until then revision ${v.airing_rev} airs as it was approved.` : 'Nothing airs until a revision is approved.'}</span>
            {v.can_approve && <span><button className="btn sm primary" onClick={onReview}><Icon name="check" size={16} />Review and approve</button></span>}
          </span>
        </Notice>
      )}
      <span className="faint">{v.rule}</span>
    </section>
  )
}

// ---- Preview --------------------------------------------------------------------------------------------------
/** A scrubbable preview of the running order, played in the browser from the files themselves: the intro, the
 *  service between its start and end with each hidden stretch drawn over it, then the closing. Nothing is rendered;
 *  on air the cuts land on the nearest clean frame, so they can be a second or two from what this shows. */
function Preview({ v, onSeekReady, onSource }: { v: V; onSeekReady: (fn: (s: number) => void) => void; onSource: (fn: () => number) => void }) {
  const segs = useMemo(() => segments(v), [v])
  const main = useRef<HTMLVideoElement>(null)
  const introV = useRef<HTMLVideoElement>(null)
  const closeV = useRef<HTMLVideoElement>(null)
  const slotOf = (role?: string) => (role === 'intro' ? introV : closeV).current
  const pauseAll = () => { main.current?.pause(); introV.current?.pause(); closeV.current?.pause() }
  const [t, setT] = useState(0)
  const [playing, setPlaying] = useState(false)
  const tick = useRef<number | null>(null)
  const tRef = useRef(0)
  tRef.current = t
  const { seg, local } = locate(segs, t)
  const hidden = seg?.role === 'main' ? v.hidden.find((h) => local >= h.start_s && local < h.end_s) ?? null : null
  const mainSeg = segs.find((s) => s.role === 'main')

  const place = (to: number, play = playing) => {
    const x = Math.min(Math.max(0, to), v.total)
    setT(x)
    const { seg: s, local: l } = locate(segs, x)
    pauseAll()
    if (s?.role === 'main' && main.current) {
      main.current.currentTime = l
      if (play) void main.current.play().catch(() => undefined)
    } else if (s && !s.image && slotOf(s.role)) {
      const el = slotOf(s.role)!
      el.currentTime = Math.max(0, x - s.from)
      if (play) void el.play().catch(() => undefined)
    }
  }
  const placeRef = useRef(place)
  placeRef.current = place
  useEffect(() => {
    onSeekReady((source) => {
      const m = segs.find((s) => s.role === 'main')
      if (!m) return
      placeRef.current(m.from + Math.max(0, source - m.inpoint))
    })
    onSource(() => {
      const r = locate(segs, tRef.current)
      return r.seg?.role === 'main' ? r.local : (main.current?.currentTime ?? 0)
    })
  }, [segs, onSeekReady, onSource])

  // The clock: the service follows its video; a picture or the slot video follows the wall clock or its own video.
  useEffect(() => {
    if (!playing) return
    let lastAt = performance.now()
    const step = () => {
      const now = performance.now()
      const dt = (now - lastAt) / 1000
      lastAt = now
      const cur = tRef.current
      const { seg: s } = locate(segs, cur)
      let next = cur + dt
      if (s?.role === 'main' && main.current && !main.current.paused) next = s.from + (main.current.currentTime - s.inpoint)
      else if (s && !s.image && s.role !== 'main' && slotOf(s.role) && !slotOf(s.role)!.paused) next = s.from + slotOf(s.role)!.currentTime
      if (next >= v.total) { setPlaying(false); setT(v.total); pauseAll(); return }
      const after = locate(segs, next).seg
      if (after !== s) placeRef.current(after.from, true)
      else setT(next)
      tick.current = requestAnimationFrame(step)
    }
    placeRef.current(tRef.current, true)
    tick.current = requestAnimationFrame(step)
    return () => { if (tick.current) cancelAnimationFrame(tick.current); pauseAll() }
  }, [playing, segs, v.total]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (main.current) main.current.muted = !!hidden?.mute }, [hidden])
  const slotFor = seg && seg.role !== 'main' ? (seg.role === 'intro' ? v.slots.intro : v.slots.closing) : null

  return (
    <div className="stack-s" data-testid="airs-preview">
      <div className="airs-screen">
        <video ref={main} className={seg?.role === 'main' ? '' : 'off'} src={`/api/library/${v.video_id}/file?inline=true#t=${mainSeg?.inpoint ?? 0}`} playsInline preload="metadata" />
        {v.slots.intro && !v.slots.intro.image && segs.some((x) => x.role === 'intro') && <video ref={introV} className={seg?.role === 'intro' ? '' : 'off'} src={`/api/library/${v.slots.intro.media_id}/file?inline=true`} playsInline preload="metadata" />}
        {v.slots.closing && !v.slots.closing.image && segs.some((x) => x.role === 'closing') && <video ref={closeV} className={seg?.role === 'closing' ? '' : 'off'} src={`/api/library/${v.slots.closing.media_id}/file?inline=true`} playsInline preload="metadata" />}
        {slotFor && slotFor.image && <img src={`/api/library/${slotFor.media_id}/file?inline=true`} alt="" />}
        {hidden && (
          <div className="airs-hide" data-testid="airs-hidden">
            {hidden.look === 'picture' && hidden.media_id && <img src={`/api/library/${hidden.media_id}/file?inline=true`} alt="" />}
            {hidden.message && <span className={hidden.look === 'picture' ? 'bo-msg on-pic' : 'bo-msg'}>{hidden.message}</span>}
          </div>
        )}
        <span className="airs-label">{seg?.role === 'intro' ? 'Intro' : seg?.role === 'closing' ? 'Closing' : hidden ? (hidden.hide ? 'Hidden now' : 'Blackout') : 'Service'}</span>
      </div>
      <Timeline v={v} segs={segs} t={t} onSeek={(x) => place(x)} />
      <div className="spread">
        <span className="cluster">
          <button className="btn sm" onClick={() => setPlaying((p) => !p)} aria-label={playing ? 'Pause' : 'Play'}>
            <Icon name={playing ? 'pause' : 'play'} size={16} />{playing ? 'Pause' : 'Play'}</button>
          <span className="num faint">{clockAt(Math.floor(t))} / {clockAt(Math.round(v.total))}</span>
        </span>
        {seg?.role === 'main' && <span className="faint num">Recording at {clockAt(Math.floor(local))}</span>}
      </div>
      <span className="faint">A preview from the files themselves. On air each cut lands on the nearest clean frame, so it can be a second or two away from what you see here.</span>
      {v.notes.map((n, i) => <span key={i} className="faint">{n}</span>)}
    </div>
  )
}

function Timeline({ v, segs, t, onSeek }: { v: V; segs: Seg[]; t: number; onSeek: (t: number) => void }) {
  const bar = useRef<HTMLDivElement>(null)
  const pct = (x: number) => `${(100 * x) / Math.max(1, v.total)}%`
  const m = segs.find((s) => s.role === 'main')
  return (
    <div className="airs-tl" ref={bar} role="slider" aria-label="Position in what airs" aria-valuemin={0} aria-valuemax={Math.round(v.total)} aria-valuenow={Math.round(t)} tabIndex={0}
      onKeyDown={(e) => { if (e.key === 'ArrowRight') onSeek(t + 5); if (e.key === 'ArrowLeft') onSeek(t - 5) }}
      onPointerDown={(e) => {
        const r = bar.current!.getBoundingClientRect()
        onSeek(((e.clientX - r.left) / r.width) * v.total)
      }}>
      {segs.map((s, i) => (
        <span key={i} className={`airs-seg ${s.role}`} style={{ left: pct(s.from), width: pct(s.to - s.from) }}>
          <span className="airs-seg-label">{s.role === 'main' ? (v.cinematic ? 'Cinematic study' : 'Service') : s.role === 'intro' ? 'Intro' : 'Closing'}</span>
        </span>
      ))}
      {m && v.hidden.map((h, i) => {
        const a = Math.max(h.start_s, m.inpoint), z = Math.min(h.end_s, m.inpoint + (m.to - m.from))
        if (z <= a) return null
        return <span key={i} className={`airs-mark ${h.hide ? 'hide' : ''}`} style={{ left: pct(m.from + a - m.inpoint), width: pct(z - a) }} title={`${clockAt(h.start_s)} – ${clockAt(h.end_s)}`} />
      })}
      <span className="airs-head" style={{ left: pct(t) }} />
    </div>
  )
}

// ---- Start and end --------------------------------------------------------------------------------------------
type Tools = { v: V; edit: boolean; busy: boolean; save: (patch: AirsChange, msg: string) => Promise<unknown>; seek: (s: number) => void; now: () => number }

function StartEnd({ v, edit, busy, save, seek, now }: Tools) {
  const a = v.airs
  const [intro, setIntro] = useState<'own' | 'slot'>(v.choice.intro)
  const [start, setStart] = useState(a.start_s !== null ? clockAt(a.start_s) : '')
  const [end, setEnd] = useState(a.end_s !== null ? clockAt(a.end_s) : '')
  const [closing, setClosing] = useState(v.choice.closing)
  useEffect(() => {
    setIntro(v.choice.intro); setClosing(v.choice.closing)
    setStart(v.airs.start_s !== null ? clockAt(v.airs.start_s) : ''); setEnd(v.airs.end_s !== null ? clockAt(v.airs.end_s) : '')
  }, [v])
  const s = start.trim() ? secondsOf(start) : null
  const e = end.trim() ? secondsOf(end) : null
  const problem = (start.trim() && s === null) || (end.trim() && e === null) ? 'Type times like 1:52 or 1:02:30.'
    : s !== null && s >= v.duration - 1 ? `The recording is ${clockAt(v.duration)} long.`
    : e !== null && e > v.duration + 0.5 ? `The recording is ${clockAt(v.duration)} long.`
    : e !== null && e <= (s ?? 0) ? 'The end comes after the start.' : ''
  const patch: AirsChange = {}
  if (intro !== v.choice.intro) patch.intro = intro
  if (s !== a.start_s && !(s === null && a.start_s === null)) patch.start_s = s
  if (e !== a.end_s && !(e === null && a.end_s === null)) patch.end_s = e
  if (closing !== v.choice.closing) patch.closing = closing
  const dirty = Object.keys(patch).length > 0
  const firstWords = v.lines.find((l) => l.start >= (s ?? v.start) - 0.05)
  const lastWords = [...v.end_lines].reverse().find((l) => l.end <= (e ?? v.duration) + 0.05)
  const cutWords = s !== null ? v.lines.find((l) => l.start < s - 0.05 && l.end > s + 0.05) : undefined
  return (
    <div className="stack" data-testid="airs-start-end">
      <div className="list">
        <label className="row choice">
          <input type="radio" name="airs-intro" checked={intro === 'own'} disabled={!edit || busy} onChange={() => setIntro('own')} />
          <span className="row-main"><span className="row-title">Keep the intro in the recording</span><span className="faint">Our intro from Settings isn't played, so there is only ever one intro.</span></span>
        </label>
        <label className="row choice">
          <input type="radio" name="airs-intro" checked={intro === 'slot'} disabled={!edit || busy || (!v.slots.intro && intro !== 'slot')} onChange={() => setIntro('slot')} />
          <span className="row-main"><span className="row-title">Play our intro first</span>
            <span className="faint">{v.slots.intro ? `${v.slots.intro.title}, then the service from its start.` : 'No intro is set yet in Settings › Service defaults.'}</span></span>
        </label>
      </div>
      <div className="airs-times">
        <Field label="Starts at">
          <span className="cluster">
            <input className="input num airs-time" inputMode="decimal" aria-label="Starts at (minutes:seconds)" placeholder={intro === 'slot' && v.suggest.at !== null ? clockAt(v.suggest.at) : '0:00'}
              value={start} disabled={!edit || busy} onChange={(x) => setStart(x.target.value)} />
            {edit && <button type="button" className="btn sm quiet" onClick={() => setStart(clockAt(Math.floor(now())))}>Preview's time</button>}
            <button type="button" className="btn sm quiet" onClick={() => seek(s ?? v.start)}>Watch</button>
          </span>
        </Field>
        <Field label="Ends at">
          <span className="cluster">
            <input className="input num airs-time" inputMode="decimal" aria-label="Ends at (minutes:seconds)" placeholder={clockAt(v.duration)}
              value={end} disabled={!edit || busy} onChange={(x) => setEnd(x.target.value)} />
            {edit && <button type="button" className="btn sm quiet" onClick={() => setEnd(clockAt(Math.ceil(now())))}>Preview's time</button>}
            <button type="button" className="btn sm quiet" onClick={() => seek(Math.max(0, (e ?? v.duration) - 10))}>Watch the end</button>
          </span>
        </Field>
      </div>
      <span className="faint">
        {intro === 'slot' && !start.trim()
          ? (v.suggest.at !== null ? `Empty start: the service starts at ${clockAt(v.suggest.at)}, ${v.suggest.how === 'picture' ? 'where its own intro ends in the picture' : 'a second before the first words'}.` : 'Empty start: no transcript yet, so it plays from its first second.')
          : 'Empty start: from its first second. Empty end: to its last.'}
        {' '}A start moves back to the clean cut at or just before it, so no words are lost.
      </span>
      {intro === 'slot' && v.suggest.at !== null && edit && <span><button type="button" className="btn sm" disabled={busy} onClick={() => setStart('')}>Use the suggestion ({clockAt(v.suggest.at)})</button></span>}
      {cutWords && <Notice tone="warn">This start is in the middle of “{cutWords.text}” ({clockAt(cutWords.start)}). Move it back so those words aren't cut.</Notice>}
      {(firstWords || lastWords) && (
        <div className="inset stack-s">
          {firstWords && <span><span className="faint">First words on air · {clockAt(firstWords.start)}</span><br />“{firstWords.text}”</span>}
          {lastWords && <span><span className="faint">Last words before the end · {clockAt(lastWords.start)}</span><br />“{lastWords.text}”</span>}
        </div>
      )}
      <label className="row choice">
        <input type="checkbox" checked={closing && !!v.slots.closing} disabled={!edit || busy || !v.slots.closing} onChange={(x) => setClosing(x.target.checked)} />
        <span className="row-main"><span className="row-title">Play our closing after it</span>
          <span className="faint">{v.slots.closing ? v.slots.closing.title : 'No closing is set yet in Settings › Service defaults.'}</span></span>
      </label>
      {problem && <span className="bad-ink">{problem}</span>}
      {edit && (
        <div className="cluster">
          <button className="btn primary" disabled={busy || !dirty || !!problem} onClick={() => void save(patch, `Saved as revision ${v.rev + 1}. It needs approval`)}>Save as revision {v.rev + 1}</button>
          {dirty && <button className="btn quiet" disabled={busy} onClick={() => { setIntro(v.choice.intro); setClosing(v.choice.closing); setStart(a.start_s !== null ? clockAt(a.start_s) : ''); setEnd(a.end_s !== null ? clockAt(a.end_s) : '') }}>Undo changes</button>}
        </div>
      )}
    </div>
  )
}

// ---- Blackouts --------------------------------------------------------------------------------------------------
type Draft = { id?: string; start: string; end: string; preset: string | null; note: string }

function Blackouts({ v, edit, busy, save, seek, now }: Tools) {
  const [draft, setDraft] = useState<Draft | null>(null)
  const items = v.airs.blackouts
  const nameOf = (id: string | null) => (v.presets.find((p) => p.id === (id ?? v.default_preset)) ?? v.presets[0])?.name
  const saveAll = async (rows: Blackout[], msg: string) =>
    !!(await save({ blackouts: rows.map(({ id, start_s, end_s, preset, note }) => ({ id, start_s, end_s, preset, note })) }, msg))
  const a = draft ? secondsOf(draft.start) : null, z = draft ? secondsOf(draft.end) : null
  const problem = !draft ? '' : a === null || z === null ? 'Type both times, like 38:18.'
    : z <= a ? 'The end comes after the start.' : z - a < 1 ? 'A blackout lasts at least a second.'
    : a >= v.duration ? `The video is ${clockAt(v.duration)} long.` : ''
  return (
    <div className="stack-s" data-testid="airs-blackouts">
      <span className="faint">Parts of the service hidden on air: the picture fades to black or your card and the sound goes quiet. Part of the revision, so they are approved with it.</span>
      {v.cinematic && <Notice>Times are in the cinematic version this service airs.</Notice>}
      {items.length === 0 && !draft && <span className="faint">None.</span>}
      {items.length > 0 && (
        <div className="list" data-testid="blackout-list">
          {items.map((b) => (
            <div key={b.id} className="row wrap">
              <Icon name="eyeoff" size={18} />
              <span className="row-main">
                <span className="row-title num">{clockAt(b.start_s)} – {clockAt(b.end_s)}</span>
                <span className="faint">{b.preset_name}{b.note ? ` · ${b.note}` : ''} · {b.skipped ? 'outside the start and end, so not needed' : b.ready ? 'Ready' : v.approved ? 'Being prepared' : 'Prepared once approved'}</span>
              </span>
              <span className="cluster">
                <button className="btn sm quiet" type="button" onClick={() => seek(b.start_s - 3)}>Watch</button>
                {edit && <button className="btn sm" disabled={busy} onClick={() => setDraft({ id: b.id, start: clockAt(b.start_s), end: clockAt(b.end_s), preset: b.preset, note: b.note })}>Change</button>}
                {edit && <button className="btn sm quiet danger" disabled={busy} onClick={() => void saveAll(items.filter((x) => x.id !== b.id), `Blackout removed in revision ${v.rev + 1}. It needs approval`)}>Remove</button>}
              </span>
            </div>
          ))}
        </div>
      )}
      {edit && !draft && <div><button className="btn sm primary" disabled={busy || items.length >= 20} onClick={() => setDraft({ start: '', end: '', preset: null, note: '' })}><Icon name="plus" size={16} />Add a blackout</button></div>}
      {edit && draft && (
        <div className="inset stack-s" data-testid="blackout-form">
          <span className="row-title">{draft.id ? 'Change this blackout' : 'New blackout'}</span>
          <div className="airs-times">
            <Field label="From">
              <span className="cluster">
                <input className="input num airs-time" inputMode="decimal" aria-label="Blackout starts (minutes:seconds)" placeholder="38:18" value={draft.start} onChange={(x) => setDraft({ ...draft, start: x.target.value })} />
                <button className="btn sm quiet" type="button" onClick={() => setDraft({ ...draft, start: clockAt(Math.floor(now())) })}>Preview's time</button>
              </span>
            </Field>
            <Field label="To">
              <span className="cluster">
                <input className="input num airs-time" inputMode="decimal" aria-label="Blackout ends (minutes:seconds)" placeholder="38:44" value={draft.end} onChange={(x) => setDraft({ ...draft, end: x.target.value })} />
                <button className="btn sm quiet" type="button" onClick={() => setDraft({ ...draft, end: clockAt(Math.ceil(now())) })}>Preview's time</button>
              </span>
            </Field>
          </div>
          <Field label="Looks like">
            <select className="input" value={draft.preset ?? ''} onChange={(x) => setDraft({ ...draft, preset: x.target.value || null })}>
              <option value="">{nameOf(null)} (the usual)</option>
              {v.presets.filter((p) => p.id !== v.default_preset).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <Field label="Note for the team (optional)">
            <input className="input" value={draft.note} maxLength={120} placeholder="What's hidden, in a few words" onChange={(x) => setDraft({ ...draft, note: x.target.value })} />
          </Field>
          {problem && (draft.start || draft.end) && <span className="bad-ink">{problem}</span>}
          <span className="faint">Saving makes revision {v.rev + 1}, which needs approval. To hide something right away without waiting, use Hide something now below.</span>
          <div className="cluster">
            <button className="btn sm primary" disabled={busy || !!problem} onClick={async () => {
              const row: Blackout = { id: draft.id ?? '', start_s: a!, end_s: z!, preset: draft.preset, note: draft.note.trim() }
              const rows = draft.id ? items.map((x) => x.id === draft.id ? row : x) : [...items, row]
              if (await saveAll(rows, `Saved as revision ${v.rev + 1}. It needs approval`)) setDraft(null)
            }}>Save blackout</button>
            {a !== null && <button className="btn sm quiet" type="button" onClick={() => seek(a - 3)}>Watch from just before</button>}
            <button className="btn sm quiet" type="button" disabled={busy} onClick={() => setDraft(null)}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}

// ---- Emergency hides ---------------------------------------------------------------------------------------------
function Hides({ v, busy, run, reload, contentId, now }: { v: V; busy: boolean; run: ReturnType<typeof useDo>['run']; reload: () => Promise<void>; contentId: number; now: () => number }) {
  const { refresh } = useStore()
  const [open, setOpen] = useState(false)
  const [from, setFrom] = useState('')
  const [to, setTo] = useState('')
  const [note, setNote] = useState('')
  const a = secondsOf(from), z = secondsOf(to)
  const problem = !from && !to ? '' : a === null || z === null ? 'Type both times, like 38:18.' : z <= a ? 'The end comes after the start.' : z - a < 1 ? 'Hide at least a second.' : ''
  const may = v.can_hide && !v.on_air
  return (
    <div className="stack-s" data-testid="airs-hides">
      <span className="faint">For something that must not go out and can't wait for approval. It fades to black with the sound off, on whatever revision airs, right away. It can only hide, so it is the one change that needs no approval. The team is told, and it stays until someone removes it.</span>
      {v.on_air && <Notice>On air now: a hide can't reach a service that already started.</Notice>}
      {v.hides.length > 0 && (
        <div className="list" data-testid="hide-list">
          {v.hides.map((h) => (
            <div key={h.id} className="row wrap">
              <Icon name="eyeoff" size={18} />
              <span className="row-main">
                <span className="row-title num">{clockAt(h.start_s)} – {clockAt(h.end_s)}</span>
                <span className="faint">Hidden without approval{h.note ? ` · ${h.note}` : ''} · {h.ready ? 'Ready' : 'Being prepared'}</span>
              </span>
              {may && h.hide_id && <button className="btn sm quiet danger" disabled={busy}
                onClick={() => void run(async () => { await api.removeHide(contentId, h.hide_id!); await Promise.all([reload(), refresh()]) }, 'Shown again as approved')}>Remove</button>}
            </div>
          ))}
        </div>
      )}
      {may && !open && <div><button className="btn sm" onClick={() => setOpen(true)}><Icon name="eyeoff" size={16} />Hide a part now</button></div>}
      {may && open && (
        <div className="inset stack-s" data-testid="hide-form">
          <div className="airs-times">
            <Field label="From">
              <span className="cluster">
                <input className="input num airs-time" inputMode="decimal" aria-label="Hide from (minutes:seconds)" placeholder="38:18" value={from} onChange={(x) => setFrom(x.target.value)} />
                <button className="btn sm quiet" type="button" onClick={() => setFrom(clockAt(Math.floor(now())))}>Preview's time</button>
              </span>
            </Field>
            <Field label="To">
              <span className="cluster">
                <input className="input num airs-time" inputMode="decimal" aria-label="Hide to (minutes:seconds)" placeholder="38:44" value={to} onChange={(x) => setTo(x.target.value)} />
                <button className="btn sm quiet" type="button" onClick={() => setTo(clockAt(Math.ceil(now())))}>Preview's time</button>
              </span>
            </Field>
          </div>
          <Field label="Why (the team sees this)"><input className="input" value={note} maxLength={120} placeholder="A name that must not go out" onChange={(x) => setNote(x.target.value)} /></Field>
          {problem && <span className="bad-ink">{problem}</span>}
          <div className="cluster">
            <button className="btn sm primary" disabled={busy || !!problem || a === null || z === null}
              onClick={async () => { if (await run(async () => { await api.addHide(contentId, { start_s: a!, end_s: z!, note: note.trim() }); await Promise.all([reload(), refresh()]); return true }, `Hidden ${clockAt(a!)} – ${clockAt(z!)} now`)) { setOpen(false); setFrom(''); setTo(''); setNote('') } }}>Hide it now</button>
            <button className="btn sm quiet" type="button" disabled={busy} onClick={() => setOpen(false)}>Cancel</button>
          </div>
        </div>
      )}
      {!v.can_hide && <span className="faint">People who schedule services can hide parts.</span>}
    </div>
  )
}
