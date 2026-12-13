import { useEffect, useMemo, useRef, useState } from 'react'
import type { ServiceAirs } from '../api'
import { Icon } from '../ui'
import { clockAt } from './Blackouts'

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

// ---- Preview --------------------------------------------------------------------------------------------------
/** A scrubbable preview of the running order, played in the browser from the files themselves: the intro, the
 *  service between its start and end with each hidden stretch drawn over it, then the closing. Nothing is rendered;
 *  on air the cuts land on the nearest clean frame, so they can be a second or two from what this shows. */
export function Preview({ v, onSeekReady, onSource }: { v: V; onSeekReady: (fn: (s: number) => void) => void; onSource?: (fn: () => number) => void }) {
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
    onSource?.(() => {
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
