import { useMemo, useRef, useState } from 'react'
import { api, can, type Blackout, type BlackoutPreset, type Content, type Media } from '../api'
import { useStore } from '../store'
import { Field, Icon, Notice, PageHead, Section, Sheet, Skeleton, useDo, useLoad } from '../ui'

const BOX = { width: 20, height: 20, marginTop: 2, accentColor: 'var(--brand)' } as const
const FADES = [0, 0.25, 0.5, 1, 2, 3]

/** 1:02:03 or 38:18 (to the second; tenths when there are any). */
export function clockAt(s: number): string {
  const t = Math.max(0, s)
  const h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60
  const ss = Number.isInteger(Math.round(sec * 10) / 10) ? String(Math.round(sec)).padStart(2, '0') : (Math.round(sec * 10) / 10).toFixed(1).padStart(4, '0')
  return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`
}

/** "38:18", "1:02:03", "2298" or "38:18.5" → seconds; null when it isn't a time. */
export function secondsOf(text: string): number | null {
  const m = text.trim().match(/^(?:(\d+):)?(?:(\d+):)?(\d+(?:\.\d+)?)$/)
  if (!m) return null
  const parts = [m[1], m[2], m[3]].filter((x) => x !== undefined).map(Number)
  return parts.reduce((acc, n) => acc * 60 + n, 0)
}

const fadeWords = (f: number) => f === 0 ? 'Cuts straight to black' : `Fades over ${f} ${f === 1 ? 'second' : 'seconds'}`
const presetLine = (p: BlackoutPreset) => [p.look === 'picture' ? 'Shows a picture' : 'Black', fadeWords(p.fade_s).toLowerCase(), p.mute ? 'sound off' : 'sound stays on', p.message ? `“${p.message}”` : ''].filter(Boolean).join(' · ')

/** What viewers see during a blackout: black or the picture, with the message. */
function CardPreview({ p }: { p: Pick<BlackoutPreset, 'look' | 'media_id' | 'message'> }) {
  const pic = p.look === 'picture' && p.media_id
  return (
    <div data-testid="blackout-preview" style={{ position: 'relative', aspectRatio: '16 / 9', width: '100%', maxWidth: 360, background: '#000', borderRadius: 10, overflow: 'hidden', display: 'grid', placeItems: 'center', containerType: 'inline-size' }}>
      {pic && <img src={`/api/library/${p.media_id}/file?inline=true`} alt="" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'contain' }} />}
      {p.message && (
        <span style={{ position: pic ? 'absolute' : 'relative', bottom: pic ? '10%' : undefined, left: 0, right: 0, padding: '.35rem .75rem', textAlign: 'center',
          color: '#fff', fontSize: 'clamp(0.55rem, 5cqw, 1.1rem)', background: pic ? 'rgba(0,0,0,.66)' : undefined }}>{p.message}</span>
      )}
      {!pic && !p.message && <span style={{ color: 'rgba(255,255,255,.45)', fontSize: 'clamp(0.55rem, 5cqw, 0.9rem)' }}>Black screen</span>}
    </div>
  )
}

/** Settings › Blackouts: the church's presets for how a hidden stretch of a live service looks and sounds. */
export function BlackoutsScreen() {
  const s = useLoad(() => api.blackoutSettings())
  const { busy, run } = useDo()
  const [editing, setEditing] = useState<BlackoutPreset | null>(null)
  const v = s.data
  const edit = !!v?.can_edit
  const save = (presets: BlackoutPreset[], def: string | undefined, msg: string) =>
    run(async () => { await api.saveBlackoutSettings({ presets: presets.map(({ media: _m, ...p }) => p), default: def }); await s.reload(); return true }, msg)
  return (
    <>
      <PageHead title="Blackouts" lede="How a hidden part of a live service looks and sounds. Add the times to hide on each service; the service video itself is never changed." />
      {!v ? <Skeleton rows={3} /> : (
        <>
          <Section title="Presets" count={v.presets.length}>
            <div className="list" data-testid="blackout-presets">
              {v.presets.map((p) => (
                <div key={p.id} className="row" style={{ alignItems: 'flex-start', gap: 12, flexWrap: 'wrap' }}>
                  <div style={{ width: 128, flex: '0 0 auto' }}><CardPreview p={p} /></div>
                  <span className="row-main" style={{ minWidth: 180 }}>
                    <span className="row-title">{p.name}{p.id === v.default && <span className="faint"> · used for new blackouts</span>}</span>
                    <span className="faint">{presetLine(p)}</span>
                  </span>
                  {edit && <span className="cluster" style={{ gap: 6 }}>
                    <button className="btn sm" disabled={busy} onClick={() => setEditing(p)}><Icon name="edit" size={16} />Change</button>
                    {p.id !== v.default && <button className="btn sm quiet" disabled={busy} onClick={() => void save(v.presets, p.id, `New blackouts use “${p.name}”`)}>Use for new ones</button>}
                  </span>}
                </div>
              ))}
            </div>
            {edit && <div style={{ marginTop: 10 }}>
              <button className="btn sm primary" disabled={busy || v.presets.length >= 12} onClick={() => setEditing({ id: '', name: '', fade_s: 0.5, look: 'black', media_id: null, mute: true, message: '' })}>
                <Icon name="plus" size={16} />Add a preset</button>
            </div>}
          </Section>
          <Section title="How it works">
            <ul className="muted" style={{ margin: 0, paddingLeft: 18 }}>
              <li>The fade happens just outside the range you choose, so every second of the range itself is hidden.</li>
              <li>Each hidden stretch is prepared ahead of time: when you save it, and again at each pre-flight check. Only those few seconds are re-made; the rest of the service plays exactly as approved.</li>
              <li>If a stretch isn't ready when the service goes live, it is cut out instead, so it is never shown. The receipt says so.</li>
              <li>Changing a preset changes every upcoming service that uses it. A service on air keeps what it started with.</li>
            </ul>
          </Section>
          {!edit && <p className="muted">Only an owner or admin changes the presets. Anyone who schedules services adds blackouts to them.</p>}
        </>
      )}
      {editing && v && (
        <PresetSheet p={editing} busy={busy} canRemove={!!editing.id && v.presets.length > 1}
          onClose={() => setEditing(null)}
          onRemove={async () => { if (await save(v.presets.filter((x) => x.id !== editing.id), v.default === editing.id ? undefined : v.default, `“${editing.name}” removed`)) setEditing(null) }}
          onSave={async (p) => {
            const list = editing.id ? v.presets.map((x) => x.id === editing.id ? p : x) : [...v.presets, p]
            if (await save(list, v.default, `“${p.name}” saved`)) setEditing(null)
          }} />
      )}
    </>
  )
}

function PresetSheet({ p, busy, canRemove, onClose, onSave, onRemove }: {
  p: BlackoutPreset; busy: boolean; canRemove: boolean; onClose: () => void; onSave: (p: BlackoutPreset) => Promise<void>; onRemove: () => Promise<void>
}) {
  const [d, setD] = useState<BlackoutPreset>(p)
  const lib = useLoad(() => api.library())
  const pictures = useMemo(() => (lib.data ?? []).filter((m: Media) => (m.kind === 'image' || (m.content_type || '').startsWith('image/')) && !m.offloaded), [lib.data])
  const ok = d.name.trim() && (d.look === 'black' || d.media_id)
  return (
    <Sheet title={p.id ? `Change “${p.name}”` : 'New blackout preset'} onClose={onClose}>
      <div className="stack">
        <CardPreview p={d} />
        <Field label="Name"><input className="input" value={d.name} maxLength={60} placeholder="Fade to black" onChange={(e) => setD({ ...d, name: e.target.value })} /></Field>
        <Field label="Fade">
          <select className="input" value={d.fade_s} onChange={(e) => setD({ ...d, fade_s: Number(e.target.value) })}>
            {FADES.map((f) => <option key={f} value={f}>{f === 0 ? 'No fade (cut)' : `${f} ${f === 1 ? 'second' : 'seconds'}`}</option>)}
          </select>
        </Field>
        <div className="stack-s">
          <span className="eyebrow">What viewers see</span>
          <div className="list">
            {([['black', 'Black', 'The picture fades to black.'], ['picture', 'A picture', 'Your logo or a slide, on black.']] as const).map(([k, label, hint]) => (
              <label key={k} className="row" style={{ cursor: 'pointer', alignItems: 'flex-start' }}>
                <input type="radio" name="look" style={BOX} checked={d.look === k} onChange={() => setD({ ...d, look: k, media_id: k === 'black' ? null : d.media_id })} />
                <span className="row-main"><span className="row-title">{label}</span><span className="faint">{hint}</span></span>
              </label>
            ))}
          </div>
        </div>
        {d.look === 'picture' && (
          <div className="stack-s">
            <span className="faint">Choose a picture from Studio › Files.</span>
            {lib.data === undefined ? <Skeleton rows={1} /> : pictures.length === 0 ? <span className="faint">No pictures in the library yet. Upload one in Studio › Files.</span> : (
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(88px, 1fr))', gap: 8 }}>
                {pictures.slice(0, 48).map((m) => (
                  <button key={m.id} type="button" className="card" aria-pressed={d.media_id === m.id} title={m.title}
                    style={{ padding: 0, aspectRatio: '16 / 9', overflow: 'hidden', outline: d.media_id === m.id ? '3px solid var(--brand)' : undefined, background: '#000' }}
                    onClick={() => setD({ ...d, media_id: m.id })}>
                    <img src={`/api/library/${m.id}/file?inline=true`} alt={m.alt || m.title} style={{ width: '100%', height: '100%', objectFit: 'contain' }} loading="lazy" />
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        <label className="row" style={{ cursor: 'pointer', alignItems: 'flex-start' }}>
          <input type="checkbox" style={BOX} checked={d.mute} onChange={(e) => setD({ ...d, mute: e.target.checked })} />
          <span className="row-main"><span className="row-title">Turn the sound off</span><span className="faint">Silent for the whole range, with a short fade either side.</span></span>
        </label>
        <Field label="Message on screen (optional)">
          <input className="input" value={d.message} maxLength={120} placeholder="We'll be right back" onChange={(e) => setD({ ...d, message: e.target.value })} />
        </Field>
        <div className="cluster">
          <button className="btn primary" disabled={busy || !ok} onClick={() => void onSave({ ...d, name: d.name.trim(), message: d.message.trim() })}>Save preset</button>
          <button className="btn quiet" disabled={busy} onClick={onClose}>Cancel</button>
          {canRemove && <button className="btn quiet danger" disabled={busy} onClick={() => void onRemove()}>Remove</button>}
        </div>
      </div>
    </Sheet>
  )
}

type Draft = { id?: string; start: string; end: string; preset: string | null; note: string }

/** A service's blackouts: the time ranges hidden on air. Changes no revision and needs no approval. */
export function BlackoutsPanel({ c }: { c: Content }) {
  const { me, go } = useStore()
  const st = useLoad(() => api.serviceBlackouts(c.id))
  const { busy, run } = useDo()
  const [draft, setDraft] = useState<Draft | null>(null)
  const player = useRef<HTMLVideoElement>(null)
  const v = st.data
  if (!v || !v.possible) return null
  const edit = v.can_edit && !v.on_air
  const nameOf = (id: string | null) => (v.presets.find((p) => p.id === (id ?? v.default)) ?? v.presets[0])?.name
  const saveAll = (items: Blackout[], msg: string) =>
    run(async () => { await api.saveServiceBlackouts(c.id, items.map(({ id, start_s, end_s, preset, note }) => ({ id, start_s, end_s, preset, note }))); await st.reload(); return true }, msg)
  const a = draft ? secondsOf(draft.start) : null, z = draft ? secondsOf(draft.end) : null
  const problem = !draft ? '' : a === null || z === null ? 'Type both times, like 38:18.'
    : z <= a ? 'The end comes after the start.' : z - a < 1 ? 'A blackout lasts at least a second.'
    : a >= v.duration ? `The video is ${clockAt(v.duration)} long.` : ''
  const seek = (t: number) => { if (player.current) { player.current.currentTime = Math.max(0, t); void player.current.play().catch(() => undefined) } }
  const playerAt = () => clockAt(Math.round((player.current?.currentTime ?? 0) * 10) / 10)
  return (
    <div className="stack-s" data-testid="blackouts-panel">
      <span className="eyebrow">Blackouts</span>
      <span className="faint">Hide parts of this service on air. The picture fades to {v.presets.length === 1 && v.presets[0].look === 'black' ? 'black' : 'black or your card'} and the sound goes quiet; the video itself isn't changed and nothing needs approving again.</span>
      {v.on_air && <Notice>On air now with the blackouts it started with. They can't change while it airs.</Notice>}
      {v.cinematic && <Notice>Times are in the version this service airs (its cinematic version).</Notice>}
      {v.items.length > 0 && (
        <div className="list" data-testid="blackout-list">
          {v.items.map((b) => (
            <div key={b.id} className="row" style={{ alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
              <Icon name="eye" size={18} />
              <span className="row-main" style={{ minWidth: 160 }}>
                <span className="row-title num">{clockAt(b.start_s)} – {clockAt(b.end_s)}</span>
                <span className="faint">{b.preset_name}{b.note ? ` · ${b.note}` : ''} · {b.skipped ? 'before where the service starts, so not needed' : b.ready ? 'Ready' : 'Being prepared'}</span>
              </span>
              <span className="cluster" style={{ gap: 6 }}>
                <button className="btn sm quiet" type="button" onClick={() => seek(b.start_s - 5)}>Watch</button>
                {edit && <button className="btn sm" disabled={busy} onClick={() => setDraft({ id: b.id, start: clockAt(b.start_s), end: clockAt(b.end_s), preset: b.preset, note: b.note })}>Change</button>}
                {edit && <button className="btn sm quiet danger" disabled={busy} onClick={() => void saveAll(v.items.filter((x) => x.id !== b.id), `Blackout ${clockAt(b.start_s)} – ${clockAt(b.end_s)} removed`)}>Remove</button>}
              </span>
            </div>
          ))}
        </div>
      )}
      <div className="clip-frame" style={{ aspectRatio: '16 / 9', width: '100%', maxWidth: 520 }}>
        <video ref={player} src={`/api/library/${v.video_id}/file?inline=true#t=${v.items[0] ? Math.max(0, v.items[0].start_s - 5) : 0}`} controls playsInline preload="metadata" />
      </div>
      {edit && !draft && (
        <div><button className="btn sm primary" disabled={busy || v.items.length >= 20} onClick={() => setDraft({ start: '', end: '', preset: null, note: '' })}>
          <Icon name="plus" size={16} />Add a blackout</button></div>
      )}
      {edit && draft && (
        <div className="card stack-s" style={{ padding: '.75rem' }} data-testid="blackout-form">
          <span className="row-title">{draft.id ? 'Change this blackout' : 'New blackout'}</span>
          <div className="cluster" style={{ gap: 12, alignItems: 'flex-end', flexWrap: 'wrap' }}>
            <span className="stack-s" style={{ gap: 4 }}>
              <span className="faint">From</span>
              <span className="cluster" style={{ gap: 6 }}>
                <input className="input num" style={{ width: 96 }} inputMode="decimal" aria-label="Blackout starts (minutes:seconds)" placeholder="38:18"
                  value={draft.start} onChange={(e) => setDraft({ ...draft, start: e.target.value })} />
                <button className="btn sm quiet" type="button" onClick={() => setDraft({ ...draft, start: playerAt() })}>Player's time</button>
              </span>
            </span>
            <span className="stack-s" style={{ gap: 4 }}>
              <span className="faint">To</span>
              <span className="cluster" style={{ gap: 6 }}>
                <input className="input num" style={{ width: 96 }} inputMode="decimal" aria-label="Blackout ends (minutes:seconds)" placeholder="38:44"
                  value={draft.end} onChange={(e) => setDraft({ ...draft, end: e.target.value })} />
                <button className="btn sm quiet" type="button" onClick={() => setDraft({ ...draft, end: playerAt() })}>Player's time</button>
              </span>
            </span>
          </div>
          <Field label="Looks like">
            <select className="input" value={draft.preset ?? ''} onChange={(e) => setDraft({ ...draft, preset: e.target.value || null })}>
              <option value="">{nameOf(null)} (the usual)</option>
              {v.presets.filter((p) => p.id !== v.default).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
          </Field>
          <Field label="Note for the team (optional)">
            <input className="input" value={draft.note} maxLength={120} placeholder="What's hidden, in a few words" onChange={(e) => setDraft({ ...draft, note: e.target.value })} />
          </Field>
          {problem && (draft.start || draft.end) && <span className="bad-ink">{problem}</span>}
          <div className="cluster">
            <button className="btn sm primary" disabled={busy || !!problem} onClick={async () => {
              const row: Blackout = { id: draft.id ?? '', start_s: a!, end_s: z!, preset: draft.preset, note: draft.note.trim() }
              const items = draft.id ? v.items.map((x) => x.id === draft.id ? row : x) : [...v.items, row]
              if (await saveAll(items, `Blackout ${clockAt(a!)} – ${clockAt(z!)} saved`)) setDraft(null)
            }}>Save blackout</button>
            {a !== null && <button className="btn sm quiet" type="button" onClick={() => seek(a - 3)}>Play from just before</button>}
            <button className="btn sm quiet" type="button" disabled={busy} onClick={() => setDraft(null)}>Cancel</button>
          </div>
        </div>
      )}
      {v.notes.filter((n) => n.includes('lackout')).map((n, i) => <span key={i} className="faint">{n}</span>)}
      <span className="faint">
        Each one is prepared ahead of time and checked in the pre-flight; one that isn't ready at go-live is cut out, never shown.
        {can(me, 'library.settings') && <> <button className="btn sm quiet" onClick={() => go('blackouts')}>Presets</button></>}
      </span>
    </div>
  )
}
