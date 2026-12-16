import { Remember } from './Remember'
import { useEffect, useRef, useState } from 'react'
import { call, can } from '../api'
import { useStore } from '../store'
import { fitWords } from '../design/autodesign'
import { box, fontOf, imageLayer, loadFonts, render, shapeLayer, textLayer, type Doc, type FontKey, type Images, type ShapeLayer } from '../design/doc'

export type Concept = {
  name: string; background: string; ink: string; accent: string; font: FontKey; body: FontKey
  align: 'left' | 'right' | 'center'; width: number; top: number; size: number; upper: boolean
  shapes: { shape: ShapeLayer['shape']; x: number; y: number; w: number; h: number; color: string; opacity: number }[]
}
type Context = { title: string; subtitle?: string; speaker?: string; date?: string; photo?: number | null; logo?: number | null }

export function compose(c: Concept, words: Context, w = 1280, h = 720): Doc {
  const u = Math.min(w, h), width = w * c.width / 100
  const x = c.align === 'center' ? (w - width) / 2 : c.align === 'right' ? w * .95 - width : w * .05
  const d: Doc = { w, h, bg: { color: c.background, media_id: words.photo, dim: .48 }, layers: [] }
  for (const s of c.shapes) {
    d.layers.push(shapeLayer(d, s.shape, { x: s.x * w / 100, y: s.y * h / 100, w: s.w * w / 100, h: s.h * h / 100,
      opacity: s.opacity / 100, fill: s.color, radius: 0, dir: c.align === 'right' ? 'right' : 'left' }))
  }
  const top = c.top / 100
  for (const [slot, y, scale, color] of [['subtitle', top - .1, .049, c.accent], ['title', top, c.size / 100, c.ink],
    ['speaker', .80, .05, c.ink], ['date', .89, .04, c.accent]] as const) {
    const text = words[slot]
    if (!text) continue
    const font = slot === 'title' ? c.font : c.body
    const layer = textLayer(d, { slot, name: slot[0].toUpperCase() + slot.slice(1), text, x, y: y * h, w: width, font,
      size: u * scale, weight: Math.max(...fontOf(font).weights), color, align: c.align, shadow: !!words.photo, upper: slot === 'title' && c.upper })
    const bottom = slot === 'subtitle' ? top - .01 : slot === 'title' ? .78 : slot === 'speaker' ? .88 : .97
    while (box(layer).h > (bottom - y) * h && layer.size > 8) layer.size--
    d.layers.push(layer)
  }
  if (words.logo) {
    const side = .096 * u
    d.layers.push(imageLayer(d, words.logo, undefined, { name: 'Logo', slot: 'logo', x: (c.align === 'right' ? .035 * w : .965 * w - side),
      y: .025 * h, w: side, h: side, fit: 'contain' }))
  }
  return fitWords(d)
}

function Preview({ doc, images }: { doc: Doc; images: Images }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let live = true
    void loadFonts(doc).then(() => { if (live && ref.current) render(ref.current.getContext('2d')!, doc, images) })
    return () => { live = false }
  }, [doc, images])
  return <canvas ref={ref} width={doc.w} height={doc.h} style={{ display: 'block', width: '100%', maxHeight: 270, objectFit: 'contain', borderRadius: 8 }} />
}

export default function DesignStudio({ words, size, images, apply }: {
  words: Context; size: { key: string; w: number; h: number }; images?: Images; apply: (concept: Concept, doc: Doc) => void
}) {
  const { me } = useStore()
  const [direction, setDirection] = useState(''), [options, setOptions] = useState<Concept[]>([])
  const [previous, setPrevious] = useState<Concept | null>(null), [attempt, setAttempt] = useState(0)
  const [busy, setBusy] = useState(false), [error, setError] = useState('')
  if (!can(me, 'jobs.create') || !can(me, 'library.write')) return null
  async function suggest() {
    setBusy(true); setError('')
    try {
      const r = await call<{ concepts: Concept[] }>('POST', '/api/designs/concepts',
        { title: words.title, direction, previous, photo: !!words.photo, size: size.key, attempt })
      setOptions(r.concepts); setAttempt(attempt + 1)
    } catch (e) { setError((e as Error).message) } finally { setBusy(false) }
  }
  return <details style={{ border: '1px solid var(--line)', padding: 14, borderRadius: 14, minWidth: 0 }}>
    <summary style={{ cursor: 'pointer', fontWeight: 700 }}>AI Design Studio</summary>
    <p className="faint">Create editable layouts with your own words. The title, design brief and layout preferences go to AI. Your photo stays here.</p>
    {previous && <p>Refining {previous.name} <button type="button" className="btn" onClick={() => setPrevious(null)}>Start fresh</button></p>}
    <textarea className="input" aria-label="Design direction" placeholder="Describe the mood, lettering, colors or changes you want" maxLength={1200}
      rows={3} value={direction} onChange={e => setDirection(e.target.value)} />
    <button type="button" className="btn primary" disabled={!words.title.trim() || busy} onClick={suggest}>{busy ? 'Designing…' : previous ? 'Refine layout' : options.length ? 'Try again' : 'Suggest layouts'}</button>
    <Remember field="design_direction" value={direction} />
    {error && <p role="alert">{error}</p>}
    <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit,minmax(min(220px,100%),1fr))', gap: 14, marginTop: 12 }}>
      {options.map((c, i) => {
        const doc = compose(c, words, size.w, size.h)
        return <div key={i}><Preview doc={doc} images={images ?? new Map()} /><p>{c.name}</p>
          <button type="button" className="btn primary" disabled={!words.title.trim()} onClick={() => apply(c, doc)}>Use layout</button>{' '}
          <button type="button" className="btn" disabled={busy} onClick={() => { setPrevious(c); setDirection('') }}>Refine</button></div>
      })}
    </div>
    {!!options.length && <button className="btn" type="button" disabled={busy} onClick={() => { setOptions([]); setPrevious(null) }}>Dismiss suggestions</button>}
  </details>
}
