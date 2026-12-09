import { useMemo, useState } from 'react'
import { api, type BlackoutPreset, type Media } from '../api'
import { Field, Icon, PageHead, Section, Sheet, Skeleton, useDo, useLoad } from '../ui'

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
        <span className={pic ? 'bo-msg on-pic' : 'bo-msg'}>{p.message}</span>
      )}
      {!pic && !p.message && <span className="bo-empty">Black screen</span>}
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
            <ul className="muted bullets">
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
