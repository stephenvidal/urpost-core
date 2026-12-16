import DesignStudio from './DesignStudio'
import '../design/fonts'
import { blankPicturePrompt, canGenerate, PicturePrompt, pictureRequest } from './PicturePrompt'
import { type PointerEvent as RPointerEvent, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, type BrandKit, type DesignFull, type Media, type PictureView, type TemplateRow } from '../api'
import {
  box, describe, type Doc, exportJpeg, fontOf, FONTS, hit, type ImageLayer, imageLayer, type Images, type Layer, loadFonts, newId, render,
  shapeLayer, type ShapeLayer, SIZES, SWATCHES, TEMPLATES, ARTISTIC, type TextLayer, textLayer, withKit, SLOTS, type Slot,
} from '../design/doc'
import { SAMPLE_ID, sampleImages } from '../design/sample'
import { candidate, type ServiceWords } from '../design/autodesign'
import { hardToRead, makeReadable, type Hard } from '../design/contrast'
import { BackLayer, Icon, Skeleton, useDo, useToast } from '../ui'
import { looksLike, sameName } from '../design/templateMatch'

type Props = {
  designId?: number; preset?: (typeof SIZES)[number]['key']; onClose: () => void; onSaved?: (d: DesignFull) => void
  /** Open a saved template: `use` starts a new thumbnail from it (the template stays as it is), `edit` changes the template itself. */
  template?: TemplateRow; open?: 'use' | 'edit'
  /** The start screen makes a new template instead of a thumbnail. */
  newTemplate?: boolean
  onTemplateSaved?: (t: TemplateRow) => void
  /** Start a new thumbnail as a copy of this saved one ("Copy it and change the words"); the original stays as it is. */
  copyOf?: number
  /** The schedule a new thumbnail is made for: it is saved with that schedule. */
  seriesId?: number | null
  /** Opened for a service: a button that saves (if needed) and makes the picture that service's thumbnail. */
  useOn?: { label: string; run: (mediaId: number) => Promise<void> }
}
type Mode = 'design' | 'template'
type Handle = 'nw' | 'ne' | 'sw' | 'se' | 'e'
type Drag = { mode: 'move' | Handle; id: string; start: { x: number; y: number }; l0: Layer; b0: { x: number; y: number; w: number; h: number } }

const today = () => new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric' })
const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v))
const mediaRefs = (d: Doc) => [d.bg.media_id, ...d.layers.map((l) => (l.type === 'image' ? l.media_id : null))].filter((x): x is number => !!x)

const blank = (doc: Doc, name: string, id = 0, version = 0): DesignFull =>
  ({ id, name, width: doc.w, height: doc.h, media_id: null, version, created_by: null, created_at: '', updated_at: '', doc })

/** The designer: a canvas to make thumbnails and title cards, and to change templates. Opens full screen over the app.
 *  A thumbnail is saved to Studio › Thumbnails; a template only changes with "Update template", and a new template is
 *  only made with "Save as a new template", which asks first. */
export default function Designer({ designId, preset, onClose, onSaved, template, open, newTemplate, onTemplateSaved, copyOf, seriesId, useOn }: Props) {
  const toast = useToast()
  const editing = !!template && open === 'edit'
  const [loaded, setLoaded] = useState<DesignFull | null>(() =>
    template ? (editing ? blank(template.doc, template.name, template.id, template.version ?? 1) : blank(template.doc, `${template.name} · ${today()}`)) : null)
  const [mode, setMode] = useState<Mode>(editing || newTemplate ? 'template' : 'design')
  const [origin, setOrigin] = useState<TemplateRow | null>(template ?? null)
  const [round, setRound] = useState(0)  // a new editor each time the canvas changes what it is (template → thumbnail)
  const [failed, setFailed] = useState('')
  useEffect(() => {
    if (!designId) return
    api.design(designId).then((d) => {
      setLoaded(d)
      if (d.template_id) api.templates().then((ts) => setOrigin(ts.find((t) => t.id === d.template_id) ?? null)).catch(() => undefined)
    }).catch((e) => setFailed(e instanceof Error ? e.message : String(e)))
  }, [designId])
  useEffect(() => {
    if (!copyOf) return
    api.design(copyOf).then((d) => {
      setLoaded(blank(d.doc, `${d.name} (copy)`))
      if (d.template_id) api.templates().then((ts) => setOrigin(ts.find((t) => t.id === d.template_id) ?? null)).catch(() => undefined)
    }).catch((e) => setFailed(e instanceof Error ? e.message : String(e)))
  }, [copyOf])

  useEffect(() => {  // the editor owns the screen while it's open
    const o = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = o }
  }, [])

  if ((designId || copyOf) && !loaded) {
    return (
      <div className="studio" role="dialog" aria-modal="true" aria-label="Designer">
        <BackLayer onBack={onClose} />
        <div className="studio-top"><button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button><strong>Designer</strong></div>
        <div className="studio-start">{failed ? <p className="muted">{failed}</p> : <Skeleton rows={2} height={180} />}</div>
      </div>
    )
  }
  if (!loaded) return <Start preset={preset} mode={mode} onClose={onClose} onStart={(doc, name, from) => { setOrigin(from ?? null); setLoaded(blank(doc, name)) }} />
  return <Editor key={round} initial={loaded} mode={mode} origin={origin} onClose={onClose} seriesId={seriesId ?? null} useOn={useOn}
    copied={!!copyOf}
    onSaved={(d) => { toast('Thumbnail saved. Find it in Studio › Thumbnails'); onSaved?.(d) }}
    onTemplate={(t) => { setOrigin(t); onTemplateSaved?.(t) }}
    onUse={(doc, t) => {  // a thumbnail from the template on the canvas; the template stays as it was saved
      setOrigin(t); setMode('design'); setLoaded(blank(doc, `${t.name} · ${today()}`)); setRound((r) => r + 1)
    }} />
}

// ---- Choosing a size and a starting point --------------------------------------------------------------
function Start({ preset, mode, onClose, onStart }: { preset?: string; mode: Mode; onClose: () => void; onStart: (d: Doc, name: string, from?: TemplateRow) => void }) {
  const [size, setSize] = useState<string>(preset ?? 'youtube')
  const [name, setName] = useState(mode === 'template' ? '' : `Thumbnail ${today()}`)
  const s = SIZES.find((x) => x.key === size) ?? SIZES[0]
  const [kit, setKit] = useState<BrandKit | null>(null)
  const [saved, setSaved] = useState<TemplateRow[]>([])
  useEffect(() => { api.templates().then(setSaved).catch(() => undefined) }, [])
  useEffect(() => { api.brandKit().then((k) => setKit(k.saved ? k : null)).catch(() => undefined) }, [])
  return (
    <div className="studio" role="dialog" aria-modal="true" aria-label="New design">
      <BackLayer onBack={onClose} />
      <div className="studio-top">
        <button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
        <span className="studio-title"><span className="eyebrow">{mode === 'template' ? 'New template' : 'New thumbnail'}</span><strong>Pick a size and a start</strong></span>
      </div>
      <div className="studio-start">
        <label className="field"><span>{mode === 'template' ? 'Template name' : 'Name'}</span><input className="input" value={name} placeholder={mode === 'template' ? 'For example: Sunday bold' : ''} onChange={(e) => setName(e.target.value)} /></label>
        {mode === 'template' && <p className="faint" style={{ margin: 0 }}>You're making a template: a starting layout for thumbnails. Pick a start, then mark which words and picture fill in from each service.</p>}
        {(() => {
          const mine = saved.filter((t) => t.width === s.w && t.height === s.h)
          if (!mine.length) return null
          return (
            <div className="field"><span>Your templates</span>
              <div className="tpl-grid">
                {mine.map((t) => (
                  <button key={`saved${t.id}`} className="tpl-card" disabled={!name.trim()} onClick={() => onStart(t.doc, name.trim(), mode === 'design' ? t : undefined)}>
                    <Preview doc={withSample(t.doc, false)} images={sampleImages()} />
                    <span className="row-title">{t.name}</span>
                  </button>
                ))}
              </div>
            </div>
          )
        })()}
        <div className="field"><span>Size</span>
          <div className="size-grid">
            {SIZES.map((x) => (
              <button key={x.key} className="size-card" aria-pressed={size === x.key} onClick={() => setSize(x.key)}>
                <span className="size-shape" style={{ aspectRatio: `${x.w} / ${x.h}` }} />
                <span className="stack-s"><strong>{x.label}</strong><span className="faint num">{x.hint}</span></span>
              </button>
            ))}
          </div>
        </div>
        <DesignStudio key={s.key} words={{ title: name, subtitle: 'Series', speaker: 'Speaker', date: 'Date' }} size={s}
          apply={(_, doc) => onStart(doc, name.trim())} />
        {[{ title: 'Built-in', list: TEMPLATES }, { title: 'Artistic', list: ARTISTIC }].map((g) => (
        <div key={g.title} className="field"><span>{g.title}</span>
          <div className="tpl-grid">
            {g.list.map((t) => {
              const doc = withKit(t.make(s.w, s.h), kit)
              return (
                <button key={t.key + s.key} className="tpl-card" disabled={!name.trim()} onClick={() => onStart(doc, name.trim())}>
                  <Preview doc={t.key === 'blank' ? doc : withSample(doc, t.photo !== false)} images={sampleImages()} />
                  <span className="stack-s"><span className="row-title">{t.label}</span><span className="faint" style={{ fontSize: ".78rem" }}>{t.blurb}</span></span>
                </button>
              )
            })}
          </div>
        </div>
        ))}
      </div>
    </div>
  )
}

/** The gallery's copy of a template with the stand-in photo in its background and in any empty photo frame. */
function withSample(d: Doc, background: boolean): Doc {
  return { ...d, bg: background ? { ...d.bg, media_id: SAMPLE_ID } : d.bg,
    layers: d.layers.map((l) => (l.type === 'image' && l.slot === 'photo' && !l.media_id ? { ...l, media_id: SAMPLE_ID } : l)) }
}

/** A small drawing of a design (template previews). */
function Preview({ doc, images }: { doc: Doc; images?: Images }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let live = true
    const draw = () => {
      const c = ref.current
      if (!c || !live) return
      const k = 360 / Math.max(doc.w, doc.h)
      c.width = Math.round(doc.w * k)
      c.height = Math.round(doc.h * k)
      const ctx = c.getContext('2d')!
      ctx.setTransform(k, 0, 0, k, 0, 0)
      render(ctx, doc, images ?? new Map())
    }
    draw()
    void loadFonts(doc).then(draw)
    for (const im of images?.values() ?? []) if (!im.complete) im.addEventListener('load', draw, { once: true })
    return () => { live = false }
  }, [doc, images])
  return <canvas ref={ref} className="tpl-canvas" style={{ aspectRatio: `${doc.w} / ${doc.h}` }} />
}

// ---- The editor ------------------------------------------------------------------------------------------
function useImages(doc: Doc) {
  const [images] = useState<Images>(() => new Map())
  const [tick, setTick] = useState(0)
  const ids = mediaRefs(doc).join(',')
  useEffect(() => {
    for (const id of ids.split(',').filter(Boolean).map(Number)) {
      if (images.has(id)) continue
      const img = new Image()
      img.onload = () => setTick((t) => t + 1)
      img.src = `/api/library/${id}/file`
      images.set(id, img)
    }
  }, [ids, images])
  return { images, tick }
}

type EditorProps = {
  initial: DesignFull; mode: Mode; origin: TemplateRow | null; onClose: () => void; onSaved: (d: DesignFull) => void
  onTemplate: (t: TemplateRow) => void; onUse: (doc: Doc, t: TemplateRow) => void
  seriesId?: number | null; useOn?: Props['useOn']; copied?: boolean
}

const READABLE_KEY = 'designer-readable'
const readableOn = () => { try { return localStorage.getItem(READABLE_KEY) !== 'off' } catch { return true } }

function Editor({ initial, mode, origin, onClose, onSaved, onTemplate, onUse, seriesId = null, useOn, copied = false }: EditorProps) {
  const [ask, setAsk] = useState<null | 'new' | 'update'>(null)
  const [menu, setMenu] = useState(false)
  const [hist, setHist] = useState<{ list: Doc[]; i: number }>({ list: [initial.doc], i: 0 })
  const last = useRef<{ key: string; at: number }>({ key: '', at: 0 })
  const [draft, setDraft] = useState<Doc | null>(null)
  const committed = hist.list[hist.i]
  const doc = draft ?? committed
  const [sel, setSel] = useState<string | null>(null)
  const [meta, setMeta] = useState({ id: initial.id, version: initial.version, name: initial.name })
  const [mediaId, setMediaId] = useState<number | null>(initial.media_id)
  const [readable, setReadable] = useState(readableOn)
  const autoFix = useRef(false)
  const [saved, setSaved] = useState({ doc: initial.id ? JSON.stringify(initial.doc) : '', name: initial.name })
  const [leaving, setLeaving] = useState(false)
  const [picking, setPicking] = useState<null | 'bg' | 'layer' | 'replace'>(null)
  const [guides, setGuides] = useState<{ v?: number; h?: number }>({})
  const [fontTick, setFontTick] = useState(0)
  const { images, tick } = useImages(doc)
  const { busy, run } = useDo()
  const toast = useToast()
  const canvas = useRef<HTMLCanvasElement>(null)
  const wrapRef = useRef<HTMLDivElement>(null)
  const textRef = useRef<HTMLTextAreaElement>(null)
  const drag = useRef<Drag | null>(null)
  const [disp, setDisp] = useState({ w: 0, h: 0 })
  const scale = disp.w / doc.w || 1
  const layer = doc.layers.find((l) => l.id === sel) ?? null
  const dirty = JSON.stringify(committed) !== saved.doc || meta.name !== saved.name

  // History: quick changes to the same thing (a slider, typing) fold into one undo step.
  const commit = useCallback((next: Doc, key = '') => {
    const now = Date.now()
    setHist((h) => {
      const merge = key && last.current.key === key && now - last.current.at < 900
      const list = [...h.list.slice(0, h.i + (merge ? 0 : 1)), next].slice(-100)
      return { list, i: list.length - 1 }
    })
    last.current = { key, at: now }
    setDraft(null)
  }, [])
  const patch = useCallback((id: string, p: Partial<Layer>, key?: string) => {
    commit({ ...committed, layers: committed.layers.map((l) => (l.id === id ? ({ ...l, ...p } as Layer) : l)) }, key ?? `${id}:${Object.keys(p).join()}`)
  }, [committed, commit])
  const setBg = (p: Partial<Doc['bg']>, key?: string) => { autoFix.current = true; commit({ ...committed, bg: { ...committed.bg, ...p } }, key ?? `bg:${Object.keys(p).join()}`) }
  const undo = () => { setDraft(null); setHist((h) => ({ ...h, i: Math.max(0, h.i - 1) })); last.current = { key: '', at: 0 } }
  const redo = () => { setDraft(null); setHist((h) => ({ ...h, i: Math.min(h.list.length - 1, h.i + 1) })); last.current = { key: '', at: 0 } }
  const add = (l: Layer) => { commit({ ...committed, layers: [...committed.layers, l] }); setSel(l.id) }
  const remove = (id: string) => { commit({ ...committed, layers: committed.layers.filter((l) => l.id !== id) }); setSel(null) }
  const duplicate = (l: Layer) => { const u = Math.min(doc.w, doc.h) * 0.03; add({ ...l, id: newId(), x: l.x + u, y: l.y + u } as Layer) }
  const move = (id: string, to: 'up' | 'down' | 'top' | 'bottom') => {
    const ls = [...committed.layers]
    const i = ls.findIndex((l) => l.id === id)
    const [l] = ls.splice(i, 1)
    const j = to === 'top' ? ls.length : to === 'bottom' ? 0 : clamp(i + (to === 'up' ? 1 : -1), 0, ls.length)
    ls.splice(j, 0, l)
    commit({ ...committed, layers: ls })
  }
  const center = (l: Layer, axis: 'x' | 'y') => {
    const b = box(l)
    patch(l.id, axis === 'x' ? { x: (doc.w - b.w) / 2 } : { y: (doc.h - b.h) / 2 })
  }

  // Draw. Fonts arrive late the first time; draw again once they're in.
  useEffect(() => { let live = true; void loadFonts(doc).then(() => live && setFontTick((t) => t + 1)); return () => { live = false } }, [doc])
  useEffect(() => {
    const c = canvas.current
    if (!c) return
    if (c.width !== doc.w) c.width = doc.w
    if (c.height !== doc.h) c.height = doc.h
    render(c.getContext('2d')!, doc, images)
  }, [doc, images, tick, fontTick])

  // Readable text: which words are hard to read on what is under them. After a background change (colour, darken or a
  // new picture once it has loaded) they are fixed by themselves when "Keep text readable" is on; one undo takes it back.
  const bgImg = committed.bg.media_id ? images.get(committed.bg.media_id) : undefined
  const bgReady = !committed.bg.media_id || !!bgImg?.complete
  const hard = useMemo<Hard[]>(() => (bgReady && mode === 'design' ? hardToRead(committed, images) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [committed, bgReady, tick, fontTick, mode])
  useEffect(() => {
    if (!autoFix.current || !bgReady || draft) return
    autoFix.current = false
    if (readable && hard.length) { commit(makeReadable(committed, hard), 'contrast'); toast(`${hard.length === 1 ? 'One text' : `${hard.length} texts`} changed colour to stay readable. Undo puts ${hard.length === 1 ? 'it' : 'them'} back.`) }
  }, [hard, bgReady, draft, readable, committed, commit, toast])

  // Fit the canvas to the space it has.
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const fit = () => {
      const r = el.getBoundingClientRect()
      const k = Math.min(r.width / doc.w, r.height / doc.h)
      setDisp({ w: Math.floor(doc.w * k), h: Math.floor(doc.h * k) })
    }
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(el)
    return () => ro.disconnect()
  }, [doc.w, doc.h])

  // Keys on a computer: delete, nudge, undo and redo, duplicate.
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement
      if (t.closest('input, textarea, select, [contenteditable]')) return
      const mod = e.metaKey || e.ctrlKey
      if (mod && e.key.toLowerCase() === 'z') { e.preventDefault(); if (e.shiftKey) redo(); else undo(); return }
      if (mod && e.key.toLowerCase() === 'y') { e.preventDefault(); redo(); return }
      if (!layer) return
      if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); remove(layer.id) }
      else if (mod && e.key.toLowerCase() === 'd') { e.preventDefault(); duplicate(layer) }
      else if (e.key === 'Escape') setSel(null)
      else if (e.key.startsWith('Arrow')) {
        e.preventDefault()
        const n = e.shiftKey ? 10 : 1
        const dx = e.key === 'ArrowLeft' ? -n : e.key === 'ArrowRight' ? n : 0, dy = e.key === 'ArrowUp' ? -n : e.key === 'ArrowDown' ? n : 0
        patch(layer.id, { x: layer.x + dx, y: layer.y + dy }, `${layer.id}:nudge`)
      }
    }
    window.addEventListener('keydown', key)
    return () => window.removeEventListener('keydown', key)
  })

  // ---- Dragging and resizing on the canvas ----
  const point = (e: RPointerEvent) => {
    const r = (e.currentTarget as HTMLElement).getBoundingClientRect()
    return { x: (e.clientX - r.left) / scale, y: (e.clientY - r.top) / scale }
  }
  const down = (e: RPointerEvent<HTMLDivElement>) => {
    const p = point(e)
    const handle = (e.target as HTMLElement).dataset.handle as Handle | undefined
    let target: Layer | null = handle && layer ? layer : hit(doc, p.x, p.y)
    if (!target) { setSel(null); return }
    if (!handle && layer && target.id !== layer.id) {
      const b = box(layer)  // a selected layer under the finger keeps the drag (it may sit under another)
      if (p.x >= b.x && p.x <= b.x + b.w && p.y >= b.y && p.y <= b.y + b.h) target = layer
    }
    setSel(target.id)
    drag.current = { mode: handle ?? 'move', id: target.id, start: p, l0: target, b0: box(target) }
    e.currentTarget.setPointerCapture(e.pointerId)
  }
  const moveTo = (e: RPointerEvent<HTMLDivElement>) => {
    const d = drag.current
    if (!d) return
    const p = point(e)
    const dx = p.x - d.start.x, dy = p.y - d.start.y
    const { l0, b0 } = d
    let next: Partial<Layer>
    const g: { v?: number; h?: number } = {}
    if (d.mode === 'move') {
      let x = l0.x + dx, y = l0.y + dy
      const snap = 8 / scale
      const cx = x + b0.w / 2, cy = y + b0.h / 2
      if (Math.abs(cx - doc.w / 2) < snap) { x = doc.w / 2 - b0.w / 2; g.v = doc.w / 2 }
      else if (Math.abs(x) < snap) { x = 0; g.v = 0 } else if (Math.abs(x + b0.w - doc.w) < snap) { x = doc.w - b0.w; g.v = doc.w }
      if (Math.abs(cy - doc.h / 2) < snap) { y = doc.h / 2 - b0.h / 2; g.h = doc.h / 2 }
      else if (Math.abs(y) < snap) { y = 0; g.h = 0 } else if (Math.abs(y + b0.h - doc.h) < snap) { y = doc.h - b0.h; g.h = doc.h }
      next = { x, y }
    } else if (d.mode === 'e' && l0.type === 'text') {
      next = { w: Math.max(l0.size, p.x - l0.x) }
    } else {
      const west = d.mode === 'nw' || d.mode === 'sw', north = d.mode === 'nw' || d.mode === 'ne'
      const ax = west ? b0.x + b0.w : b0.x, ay = north ? b0.y + b0.h : b0.y
      const min = Math.min(doc.w, doc.h) * 0.02
      if (l0.type === 'shape') {
        const w = Math.max(min, west ? ax - p.x : p.x - ax), h = Math.max(min, north ? ay - p.y : p.y - ay)
        next = { x: west ? ax - w : ax, y: north ? ay - h : ay, w, h }
      } else {
        const s = Math.max(0.05, (Math.abs(p.x - ax) + Math.abs(p.y - ay)) / (b0.w + b0.h))
        const w = b0.w * s, h = b0.h * s
        const pos = { x: west ? ax - w : ax, y: north ? ay - h : ay }
        next = l0.type === 'text' ? { ...pos, w, size: Math.max(6, Math.round(l0.size * s)) } : { ...pos, w, h }
      }
    }
    setGuides(g)
    setDraft({ ...committed, layers: committed.layers.map((l) => (l.id === d.id ? ({ ...l, ...next } as Layer) : l)) })
  }
  const up = () => {
    if (drag.current && draft) commit(draft)
    drag.current = null
    setGuides({})
  }

  const save = async () => {
    if (mode === 'template') {
      if (!meta.id) { setAsk('new'); return }
      const t = await api.updateTemplate(meta.id, { version: meta.version, name: meta.name, doc: committed })
      setMeta({ id: t.id, version: t.version ?? meta.version + 1, name: t.name })
      setSaved({ doc: JSON.stringify(committed), name: t.name })
      onTemplate(t)
      toast(`Template “${t.name}” updated`)
      return
    }
    const picture = await exportJpeg(committed, images)
    const r = await api.saveDesign({ id: meta.id || undefined, name: meta.name, doc: committed, version: meta.id ? meta.version : undefined, picture, templateId: origin?.id, seriesId })
    setMeta({ id: r.id, version: r.version, name: r.name })
    setSaved({ doc: JSON.stringify(committed), name: r.name })
    setMediaId(r.media_id)
    onSaved(r)
    return r.media_id
  }
  // "Use it on the service": save first when there is anything unsaved, then the saved picture becomes its thumbnail.
  const useIt = async () => {
    const id = dirty || !meta.id ? await save() : mediaId
    if (!id) throw new ApiError(0, 'Save the thumbnail first')
    await useOn!.run(id)
  }
  // Saved as a new template (after the person said yes). In template mode the canvas becomes that template.
  const savedNew = (t: TemplateRow) => {
    setAsk(null)
    onTemplate(t)
    if (mode === 'template') { setMeta({ id: t.id, version: t.version ?? 1, name: t.name }); setSaved({ doc: JSON.stringify(committed), name: t.name }) }
    toast(`New template “${t.name}” saved. Find it in Studio › Templates`)
  }
  const updatedOrigin = (t: TemplateRow) => { setAsk(null); onTemplate(t); toast(`Template “${t.name}” updated`) }
  const mayChangeOrigin = !!origin && origin.can_change !== false
  const word = (a: string, b: string) => <>{a}<span className="hide-narrow"> {b}</span></>
  const primary = mode === 'template' ? (meta.id ? (dirty ? word('Update', 'template') : word('Template', 'saved')) : word('Save', 'template')) : (meta.id && !dirty ? 'Saved' : word('Save', 'thumbnail'))

  const selBox = layer ? box(layer) : null
  return (
    <div className="studio" role="dialog" aria-modal="true" aria-label="Designer">
      <BackLayer onBack={() => (dirty ? setLeaving(true) : onClose())} />
      <div className="studio-top">
        <button className="icon-btn" aria-label="Close" onClick={() => (dirty ? setLeaving(true) : onClose())}><Icon name="x" /></button>
        <input className="studio-name" value={meta.name} aria-label={mode === 'template' ? 'Template name' : 'Thumbnail name'} onChange={(e) => setMeta({ ...meta, name: e.target.value })} />
        <button className="icon-btn" aria-label="Undo" disabled={hist.i === 0} onClick={undo}><Icon name="undo" /></button>
        <button className="icon-btn" aria-label="Redo" disabled={hist.i === hist.list.length - 1} onClick={redo}><Icon name="redo" /></button>
        <span className="studio-menu-wrap">
          <button className="btn sm quiet" aria-label="Template options" aria-haspopup="menu" aria-expanded={menu} disabled={busy} onClick={() => setMenu((m) => !m)}>
            <Icon name="copy" size={18} /><span className="hide-narrow">Template</span>
          </button>
          {menu && <>
            <button className="studio-menu-scrim" aria-label="Close menu" onClick={() => setMenu(false)} />
            <div className="studio-menu card" role="menu">
              {mode === 'template' && !!meta.id && origin && (
                <button role="menuitem" onClick={() => { setMenu(false); onUse(committed, origin) }}>
                  <strong>Use this template</strong><span className="faint">Make a thumbnail from what's on the canvas. The template stays as it was saved.</span>
                </button>
              )}
              {mode === 'design' && origin && mayChangeOrigin && (
                <button role="menuitem" onClick={() => { setMenu(false); setAsk('update') }}>
                  <strong>Update “{origin.name}”</strong><span className="faint">Make this layout the template. Thumbnails already made from it don't change.</span>
                </button>
              )}
              <button role="menuitem" disabled={!meta.name.trim()} onClick={() => { setMenu(false); setAsk('new') }}>
                <strong>Save as a new template…</strong><span className="faint">Adds another template beside the ones you have. You'll be asked to confirm.</span>
              </button>
            </div>
          </>}
        </span>
        <button className="btn primary sm" disabled={busy || !meta.name.trim() || (!dirty && !!meta.id)} onClick={() => void run(save)}>
          <Icon name="check" size={18} />{busy ? 'Saving…' : primary}
        </button>
        {useOn && mode === 'design' && (
          <button className="btn sm" disabled={busy || !meta.name.trim()} onClick={() => void run(useIt)}><Icon name="send" size={18} /><span className="hide-narrow">{useOn.label}</span><span className="show-narrow">Use it</span></button>
        )}
      </div>
      <div className={`studio-context ${mode}`} role="note">
        {mode === 'template'
          ? <><span className="pill brand">Template</span><span>{meta.id ? <>You're changing the template itself. <span className="hide-narrow">Thumbnails already made from it don't change.</span></> : 'A new template. Save template asks you to confirm.'}</span></>
          : origin
            ? <><span className="pill">Thumbnail</span><span>Made from the template <strong>“{origin.name}”</strong>. Saving keeps the template as it is.</span></>
            : copied
              ? <><span className="pill">Copy</span><span>A copy: change the words, keep the look. The thumbnail you copied stays as it is.</span></>
              : <><span className="pill">Thumbnail</span><span>Saved to Studio › Thumbnails.</span></>}
      </div>
      <div className="studio-body">
        <div className="stage-wrap" ref={wrapRef} style={{ '--ar': doc.w / doc.h } as React.CSSProperties}>
          <div className="stage" style={{ width: disp.w, height: disp.h }} onPointerDown={down} onPointerMove={moveTo} onPointerUp={up} onPointerCancel={up}
            onDoubleClick={() => layer?.type === 'text' && textRef.current?.focus()}>
            <canvas ref={canvas} aria-label="Design canvas" />
            {guides.v !== undefined && <span className="guide v" style={{ left: guides.v * scale }} />}
            {guides.h !== undefined && <span className="guide h" style={{ top: guides.h * scale }} />}
            {selBox && (
              <div className="sel" style={{ left: selBox.x * scale, top: selBox.y * scale, width: selBox.w * scale, height: selBox.h * scale }}>
                {(['nw', 'ne', 'sw', 'se'] as Handle[]).map((h) => <span key={h} className={`handle ${h}`} data-handle={h} />)}
                {layer?.type === 'text' && <span className="handle e" data-handle="e" />}
              </div>
            )}
          </div>
        </div>
        <div className="studio-panel">
          <div className="add-bar" role="toolbar" aria-label="Add">
            <button onClick={() => add(textLayer(doc))}><Icon name="text" />Text</button>
            <button onClick={() => add(shapeLayer(doc, 'rect'))}><Icon name="square" />Box</button>
            <button onClick={() => add(shapeLayer(doc, 'ellipse'))}><Icon name="circle" />Circle</button>
            <button onClick={() => add(shapeLayer(doc, 'fade'))}><Icon name="fade" />Fade</button>
            <button onClick={() => setPicking('layer')}><Icon name="image" />Picture</button>
          </div>
          {layer ? (
            <div className="panel-body">
              <div className="spread">
                <span className="stack-s" style={{ minWidth: 0 }}><span className="eyebrow">{layer.type === 'text' ? 'Text' : layer.type === 'image' ? 'Picture' : describe(layer)}</span></span>
                <button className="btn sm quiet" onClick={() => setSel(null)}>Done</button>
              </div>
              {layer.type === 'text' && <TextPanel l={layer} patch={patch} textRef={textRef} />}
              {layer.type === 'shape' && <ShapePanel l={layer} patch={patch} />}
              {layer.type === 'image' && <ImagePanel l={layer} patch={patch} onReplace={() => setPicking('replace')} />}
              {(layer.type === 'text' || layer.type === 'image') && (
                <label className="field"><span>Fills in from the service</span>
                  <select className="select" value={layer.slot ?? ''} onChange={(e) => patch(layer.id, { slot: (e.target.value || undefined) as Slot | undefined })}>
                    <option value="">Nothing (stays as typed)</option>
                    {SLOTS.filter((x) => x.kinds.includes(layer.type as 'text' | 'image')).map((x) => <option key={x.key} value={x.key}>{x.label}</option>)}
                  </select>
                </label>
              )}
              <Slider label="See-through" value={Math.round((1 - layer.opacity) * 100)} min={0} max={90} unit="%" onChange={(v) => patch(layer.id, { opacity: 1 - v / 100 })} />
              <div className="field"><span>Arrange</span>
                <div className="tool-row">
                  <button className="btn sm" onClick={() => move(layer.id, 'top')}><Icon name="front" size={18} />Front</button>
                  <button className="btn sm" onClick={() => move(layer.id, 'up')}>Forward</button>
                  <button className="btn sm" onClick={() => move(layer.id, 'down')}>Backward</button>
                  <button className="btn sm" onClick={() => move(layer.id, 'bottom')}><Icon name="back" size={18} />Back</button>
                  <button className="btn sm" onClick={() => center(layer, 'x')}>Center across</button>
                  <button className="btn sm" onClick={() => center(layer, 'y')}>Center down</button>
                </div>
              </div>
              <div className="tool-row">
                <button className="btn sm" onClick={() => duplicate(layer)}><Icon name="copy" size={18} />Duplicate</button>
                <button className="btn sm danger" onClick={() => remove(layer.id)}><Icon name="trash" size={18} />Delete</button>
              </div>
            </div>
          ) : (
            <div className="panel-body">
              <QuickWords doc={doc} onSelect={setSel} patch={patch} />
              {mode === 'design' && <LayoutSwitch doc={committed} images={images} onPick={(d) => { commit(d); setSel(null); toast('New layout, same words. Undo goes back.') }} />}
              <ReadableNote hard={hard} on={readable} onFix={() => commit(makeReadable(committed, hard), 'contrast')}
                onToggle={(v) => { setReadable(v); try { localStorage.setItem(READABLE_KEY, v ? 'on' : 'off') } catch { /* a remembered choice is a convenience */ } }} show={mode === 'design'} />
              <BackgroundPanel doc={doc} setBg={setBg} images={images} onPick={() => setPicking('bg')} />
              <div className="field"><span>Layers</span>
                {doc.layers.length === 0 ? <p className="faint" style={{ margin: 0 }}>Add text, a box or a picture with the buttons above.</p> : (
                  <div className="list">
                    {[...doc.layers].reverse().map((l) => (
                      <div key={l.id} className="layer-row">
                        <button className="layer-pick" onClick={() => setSel(l.id)}>
                          <Icon name={l.type === 'text' ? 'text' : l.type === 'image' ? 'image' : l.shape === 'ellipse' ? 'circle' : l.shape === 'fade' ? 'fade' : 'square'} size={18} />
                          <span className="clip">{describe(l)}</span>
                        </button>
                        <button className="icon-btn" aria-label={l.hidden ? 'Show' : 'Hide'} aria-pressed={!l.hidden} onClick={() => patch(l.id, { hidden: !l.hidden })}><Icon name={l.hidden ? 'eyeoff' : 'eye'} size={18} /></button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
              <p className="faint" style={{ margin: 0 }}>{doc.w} × {doc.h}. Tap something on the canvas to change it; drag to move it, and pull a corner to resize.</p>
            </div>
          )}
        </div>
      </div>
      {picking && (
        <PicturePicker onClose={() => setPicking(null)} onPick={(m, natural) => {
          if (picking === 'bg') setBg({ media_id: m.id })
          else if (picking === 'replace' && layer?.type === 'image') patch(layer.id, { media_id: m.id })
          else add(imageLayer(doc, m.id, natural))
          setPicking(null)
        }} />
      )}
      {ask === 'new' && <NewTemplateDialog doc={committed} name={mode === 'template' ? meta.name : origin ? `${meta.name}` : meta.name}
        onCancel={() => setAsk(null)} onSaved={savedNew} onUpdateInstead={mode === 'design' && mayChangeOrigin ? () => setAsk('update') : undefined} origin={origin} />}
      {ask === 'update' && origin && <UpdateTemplateDialog doc={committed} template={origin} onCancel={() => setAsk(null)} onSaved={updatedOrigin} />}
      {leaving && (
        <div className="studio-confirm" role="alertdialog" aria-label="Unsaved changes">
          <BackLayer onBack={() => setLeaving(false)} />
          <div className="card pad stack">
            <strong className="h-card">Leave without saving?</strong>
            <p className="muted" style={{ margin: 0 }}>Your changes to this {mode === 'template' ? 'template' : 'thumbnail'} will be lost.</p>
            <div className="cluster">
              <button className="btn primary" onClick={() => setLeaving(false)}>Keep editing</button>
              <button className="btn danger" onClick={onClose}>Leave</button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}

// ---- Panels ----------------------------------------------------------------------------------------------
const WEIGHT: Record<number, string> = { 400: 'Regular', 600: 'Semi', 700: 'Bold', 800: 'Extra', 900: 'Heavy' }
type Patch = (id: string, p: Partial<Layer>, key?: string) => void

function Slider({ label, value, min, max, step = 1, unit = '', onChange }: { label: string; value: number; min: number; max: number; step?: number; unit?: string; onChange: (v: number) => void }) {
  return (
    <label className="slider">
      <span className="spread"><span>{label}</span><span className="num faint">{Math.round(value * 100) / 100}{unit}</span></span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} />
    </label>
  )
}

function Colors({ label, value, onChange }: { label: string; value: string; onChange: (c: string) => void }) {
  return (
    <div className="field"><span>{label}</span>
      <div className="swatches">
        {SWATCHES.map((c) => <button key={c} className="swatch" style={{ background: c }} aria-label={c} aria-pressed={value.toLowerCase() === c} onClick={() => onChange(c)} />)}
        <label className="swatch custom" aria-label="Other colour" style={{ background: SWATCHES.includes(value.toLowerCase()) ? undefined : value }}>
          <input type="color" value={value} onChange={(e) => onChange(e.target.value)} />
          <Icon name="plus" size={16} />
        </label>
      </div>
    </div>
  )
}

function Seg<T extends string | number>({ value, options, onChange, label }: { value: T; options: { v: T; label: ReactNode; disabled?: boolean }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => <button key={String(o.v)} type="button" aria-pressed={value === o.v} disabled={o.disabled} onClick={() => onChange(o.v)}>{o.label}</button>)}
    </div>
  )
}

function Toggle({ label, on, onChange }: { label: string; on: boolean; onChange: (v: boolean) => void }) {
  return <label className="check"><input type="checkbox" checked={on} onChange={(e) => onChange(e.target.checked)} />{label}</label>
}

function TextPanel({ l, patch, textRef }: { l: TextLayer; patch: Patch; textRef: React.RefObject<HTMLTextAreaElement | null> }) {
  const f = fontOf(l.font)
  const weights = f.weights
  return (
    <>
      <textarea ref={textRef} className="textarea" style={{ minHeight: 84 }} value={l.text} aria-label="Words" onChange={(e) => patch(l.id, { text: e.target.value })} />
      <div className="field"><span>Font</span>
        <div className="font-chips">
          {FONTS.map((x) => (
            <button key={x.key} aria-pressed={l.font === x.key} style={{ fontFamily: `"${x.family}"`, fontWeight: x.weights.includes(700) ? 700 : 400 }}
              onClick={() => patch(l.id, { font: x.key, weight: x.weights.includes(l.weight) ? l.weight : x.weights[x.weights.length > 1 ? 1 : 0] })}>
              {x.label}
            </button>
          ))}
        </div>
      </div>
      <Slider label="Size" value={l.size} min={8} max={Math.max(320, l.size)} onChange={(v) => patch(l.id, { size: v })} />
      <div className="stack">
        <div className="field"><span>Weight</span>
          <Seg label="Weight" value={weights.includes(l.weight) ? l.weight : weights[0]} onChange={(v) => patch(l.id, { weight: v })}
            options={weights.map((w) => ({ v: w, label: WEIGHT[w] ?? w }))} />
        </div>
        <div className="field"><span>Align</span>
          <Seg label="Align" value={l.align} onChange={(v) => patch(l.id, { align: v })}
            options={[{ v: 'left', label: <Icon name="alignl" size={18} /> }, { v: 'center', label: <Icon name="alignc" size={18} /> }, { v: 'right', label: <Icon name="alignr" size={18} /> }]} />
        </div>
      </div>
      <Colors label="Colour" value={l.color} onChange={(c) => patch(l.id, { color: c })} />
      <div className="two">
        <Toggle label="Capitals" on={l.upper} onChange={(v) => patch(l.id, { upper: v })} />
        <Toggle label="Shadow" on={l.shadow} onChange={(v) => patch(l.id, { shadow: v })} />
      </div>
      <Slider label="Letter spacing" value={l.spacing} min={0} max={0.5} step={0.01} onChange={(v) => patch(l.id, { spacing: v })} />
      <Slider label="Line height" value={l.line} min={0.8} max={2} step={0.02} onChange={(v) => patch(l.id, { line: v })} />
      <Slider label="Outline" value={l.outline} min={0} max={Math.max(4, Math.round(l.size / 6))} onChange={(v) => patch(l.id, { outline: v })} />
      {l.outline > 0 && <Colors label="Outline colour" value={l.outlineColor} onChange={(c) => patch(l.id, { outlineColor: c })} />}
    </>
  )
}

function ShapePanel({ l, patch }: { l: ShapeLayer; patch: Patch }) {
  return (
    <>
      <Colors label="Colour" value={l.fill} onChange={(c) => patch(l.id, { fill: c })} />
      {l.shape === 'rect' && <Slider label="Rounded corners" value={l.radius} min={0} max={Math.round(Math.min(l.w, l.h) / 2)} onChange={(v) => patch(l.id, { radius: v })} />}
      {l.shape === 'fade' && (
        <div className="field"><span>Solid side</span>
          <Seg label="Solid side" value={l.dir} onChange={(v) => patch(l.id, { dir: v })}
            options={[{ v: 'left', label: 'Left' }, { v: 'right', label: 'Right' }, { v: 'up', label: 'Top' }, { v: 'down', label: 'Bottom' }]} />
        </div>
      )}
    </>
  )
}

function ImagePanel({ l, patch, onReplace }: { l: ImageLayer; patch: Patch; onReplace: () => void }) {
  return (
    <>
      <div className="tool-row"><button className="btn sm" onClick={onReplace}><Icon name="image" size={18} />Change picture</button></div>
      <div className="field"><span>Fit</span>
        <Seg label="Fit" value={l.fit} onChange={(v) => patch(l.id, { fit: v })} options={[{ v: 'cover', label: 'Fill the box' }, { v: 'contain', label: 'Show it all' }]} />
      </div>
      <Toggle label="Round (circle)" on={l.circle} onChange={(v) => patch(l.id, { circle: v })} />
      {!l.circle && <Slider label="Rounded corners" value={l.radius} min={0} max={Math.round(Math.min(l.w, l.h) / 2)} onChange={(v) => patch(l.id, { radius: v })} />}
    </>
  )
}

function BackgroundPanel({ doc, setBg, images, onPick }: { doc: Doc; setBg: (p: Partial<Doc['bg']>, key?: string) => void; images: Images; onPick: () => void }) {
  const bg = doc.bg
  const img = bg.media_id ? images.get(bg.media_id) : undefined
  return (
    <>
      <p className="eyebrow" style={{ margin: 0 }}>Background</p>
      <div className="bg-pic">
        {bg.media_id ? <img src={img?.src ?? `/api/library/${bg.media_id}/file`} alt="" /> : <span className="faint">No picture</span>}
        <div className="cluster">
          <button className="btn sm" onClick={onPick}><Icon name="image" size={18} />{bg.media_id ? 'Change' : 'Choose a picture'}</button>
          {bg.media_id ? <button className="btn sm quiet" onClick={() => setBg({ media_id: null })}>Remove</button> : null}
        </div>
      </div>
      <AiBackground doc={doc} onUse={(id) => setBg({ media_id: id })} />
      {bg.media_id ? (
        <>
          <Slider label="Zoom" value={bg.zoom ?? 1} min={1} max={3} step={0.01} onChange={(v) => setBg({ zoom: v })} />
          <Slider label="Left to right" value={Math.round((bg.fx ?? 0.5) * 100)} min={0} max={100} unit="%" onChange={(v) => setBg({ fx: v / 100 })} />
          <Slider label="Top to bottom" value={Math.round((bg.fy ?? 0.5) * 100)} min={0} max={100} unit="%" onChange={(v) => setBg({ fy: v / 100 })} />
        </>
      ) : null}
      <Slider label="Darken" value={Math.round((bg.dim ?? 0) * 100)} min={0} max={85} unit="%" onChange={(v) => setBg({ dim: v / 100 })} />
      <Colors label="Colour" value={bg.color} onChange={(c) => setBg({ color: c })} />
    </>
  )
}

// ---- Pictures: from the library, a new upload, or a frame of a recording ----------------------------------
function PicturePicker({ onClose, onPick }: { onClose: () => void; onPick: (m: Media, natural?: { w: number; h: number }) => void }) {
  const [tab, setTab] = useState<'library' | 'frame'>('library')
  const [lib, setLib] = useState<Media[] | null>(null)
  const { busy, run } = useDo()
  useEffect(() => { void api.library().then(setLib) }, [])
  const pics = (lib ?? []).filter((m) => m.content_type === 'image/jpeg' || m.content_type === 'image/png' || m.content_type === 'image/webp')
  const videos = (lib ?? []).filter((m) => m.content_type.startsWith('video/') || (m.kind === 'recording' && !m.content_type.startsWith('audio/')))
  const choose = (m: Media) => {
    const img = new Image()
    img.onload = () => onPick(m, { w: img.naturalWidth, h: img.naturalHeight })
    img.onerror = () => onPick(m)
    img.src = `/api/library/${m.id}/file`
  }
  return (
    <div className="studio-picker" role="dialog" aria-modal="true" aria-label="Choose a picture">
      <BackLayer onBack={onClose} />
      <button className="scrim" aria-label="Close" onClick={onClose} tabIndex={-1} />
      <div className="sheet">
        <span className="grip" />
        <div className="sheet-head">
          <div><p className="eyebrow">Picture</p><h2>Choose a picture</h2></div>
          <button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
        </div>
        <div><Seg label="Where from" value={tab} onChange={setTab} options={[{ v: 'library', label: 'Library' }, { v: 'frame', label: 'Frame from a video' }]} /></div>
        {tab === 'library' ? (
          <>
            <label className="drop">
              <span className="glyph gold"><Icon name="upload" size={20} /></span>
              <span className="row-main"><span className="row-title">{busy ? 'Adding…' : 'Add a new picture'}</span><span className="muted">JPEG or PNG. It goes into the Library too.</span></span>
              <input type="file" accept="image/jpeg,image/png,image/webp,image/avif,image/bmp,image/tiff" hidden disabled={busy} onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) void run(async () => choose(await api.upload(f, f.name, 'image')))
              }} />
            </label>
            {lib === null ? <Skeleton rows={1} height={120} /> : pics.length === 0 ? <p className="muted">No pictures in the Library yet.</p> : (
              <div className="pick-grid">
                {pics.map((m) => (
                  <button key={m.id} className="pick" onClick={() => choose(m)}>
                    <img src={`/api/library/${m.id}/file`} alt="" loading="lazy" />
                    <span className="clip faint">{m.title}</span>
                  </button>
                ))}
              </div>
            )}
          </>
        ) : <FrameGrab videos={videos} onDone={(m) => choose(m)} />}
      </div>
    </div>
  )
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

function FrameGrab({ videos, onDone }: { videos: Media[]; onDone: (m: Media) => void }) {
  const [vid, setVid] = useState<number | null>(videos[0]?.id ?? null)
  const [dur, setDur] = useState(0)
  const [at, setAt] = useState(0)
  const ref = useRef<HTMLVideoElement>(null)
  const { busy, run } = useDo()
  const toast = useToast()
  const title = useMemo(() => videos.find((v) => v.id === vid)?.title ?? 'video', [videos, vid])
  if (!videos.length) return <p className="muted">There are no recordings in the Library yet.</p>
  const grab = async () => {
    const v = ref.current!
    const c = document.createElement('canvas')
    c.width = v.videoWidth
    c.height = v.videoHeight
    c.getContext('2d')!.drawImage(v, 0, 0)
    const blob = await new Promise<Blob | null>((ok) => c.toBlob(ok, 'image/jpeg', 0.92))
    if (!blob) throw new ApiError(0, "Couldn't take the frame")
    const name = `Frame from ${title} at ${mmss(at)}`
    const m = await api.upload(new File([blob], 'frame.jpg', { type: 'image/jpeg' }), name, 'image')
    toast('Frame added to the Library')
    onDone(m)
  }
  return (
    <div className="stack">
      <label className="field"><span>Recording</span>
        <select className="select" value={vid ?? ''} onChange={(e) => { setVid(Number(e.target.value)); setAt(0) }}>
          {videos.map((v) => <option key={v.id} value={v.id}>{v.title}</option>)}
        </select>
      </label>
      {vid && (
        <div className="frame-box">
          <video ref={ref} key={vid} src={`/api/library/${vid}/file`} muted playsInline preload="auto"
            onLoadedMetadata={(e) => { setDur(e.currentTarget.duration || 0); e.currentTarget.currentTime = Math.min(1, e.currentTarget.duration || 0) }} />
        </div>
      )}
      <Slider label="Moment" value={Math.round(at)} min={0} max={Math.max(1, Math.floor(dur))} unit={` s · ${mmss(at)}`} onChange={(v) => { setAt(v); if (ref.current) ref.current.currentTime = v }} />
      <button className="btn primary" disabled={busy || !dur} onClick={() => void run(grab)}><Icon name="image" size={18} />Use this frame</button>
    </div>
  )
}


// ---- Templates: a new one only on purpose, an update only after saying so ------------------------------------
/** "Save as a new template": the second step. Names the template, says how many there are at this size and which
 *  one this looks like, and offers to update that one instead. Nothing is saved until "Yes, save a new template". */
function NewTemplateDialog({ doc, name: start, origin, onCancel, onSaved, onUpdateInstead }: {
  doc: Doc; name: string; origin: TemplateRow | null; onCancel: () => void; onSaved: (t: TemplateRow) => void; onUpdateInstead?: () => void
}) {
  const [name, setName] = useState(start)
  const [list, setList] = useState<TemplateRow[] | null>(null)
  const { busy, run } = useDo()
  useEffect(() => { api.templates().then(setList).catch(() => setList([])) }, [])
  const here = (list ?? []).filter((t) => t.width === doc.w && t.height === doc.h)
  const taken = here.find((t) => sameName(t.name, name)) ?? (list ?? []).find((t) => sameName(t.name, name))
  const like = here.find((t) => looksLike(name, doc, t))
  return (
    <div className="studio-confirm" role="alertdialog" aria-modal="true" aria-label="Save another template?">
      <BackLayer onBack={onCancel} />
      <div className="card pad stack">
        <strong className="h-card">Save another template?</strong>
        <p className="muted" style={{ margin: 0 }}>
          This adds a new template{list ? <> beside the {here.length === 0 ? 'none' : here.length} you have at {doc.w} × {doc.h}</> : ''}. It doesn't change any template you already have.
          {origin && onUpdateInstead ? ' To change the template you started from, update it instead.' : ''}
        </p>
        <label className="field"><span>Name of the new template</span>
          <input className="input" value={name} autoFocus onChange={(e) => setName(e.target.value)} aria-invalid={!!taken} />
        </label>
        {taken && <p className="bad-ink" style={{ margin: 0 }}>There's already a template called “{taken.name}”. Pick another name, or update that one.</p>}
        {!taken && like && <p className="notice-inline" style={{ margin: 0 }}>This looks a lot like “{like.name}”. If you meant to change that one, update it instead of making a copy.</p>}
        <div className="cluster">
          <button className="btn primary" disabled={busy || !name.trim() || !!taken || list === null}
            onClick={() => void run(async () => { onSaved(await api.saveTemplate(name.trim(), doc)) })}>Yes, save a new template</button>
          {onUpdateInstead && origin && <button className="btn" disabled={busy} onClick={onUpdateInstead}>Update “{origin.name}” instead</button>}
          <button className="btn quiet" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

/** "Update template" from a thumbnail: the template takes this layout. */
function UpdateTemplateDialog({ doc, template, onCancel, onSaved }: { doc: Doc; template: TemplateRow; onCancel: () => void; onSaved: (t: TemplateRow) => void }) {
  const { busy, run } = useDo()
  const fits = template.width === doc.w && template.height === doc.h
  return (
    <div className="studio-confirm" role="alertdialog" aria-modal="true" aria-label={`Update ${template.name}?`}>
      <BackLayer onBack={onCancel} />
      <div className="card pad stack">
        <strong className="h-card">Update “{template.name}”?</strong>
        {fits
          ? <p className="muted" style={{ margin: 0 }}>New thumbnails made from it will start with this layout, words and pictures. Thumbnails already made{template.used_by ? ` (${template.used_by})` : ''} don't change.</p>
          : <p className="bad-ink" style={{ margin: 0 }}>This canvas is {doc.w} × {doc.h} and the template is {template.width} × {template.height}, so save it as a new template instead.</p>}
        <div className="cluster">
          <button className="btn primary" disabled={busy || !fits} onClick={() => void run(async () => {
            const fresh = (await api.templates()).find((t) => t.id === template.id)
            if (!fresh) throw new Error('That template was removed. Save this as a new template instead.')
            onSaved(await api.updateTemplate(template.id, { version: fresh.version ?? 1, doc }))
          })}>Update template</button>
          <button className="btn quiet" onClick={onCancel}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

// ---- Quick edit, layout switch, readable text, AI background --------------------------------------------------
/** Every visible text on the design as a plain list, so changing the words needs no tapping on the canvas. */
function QuickWords({ doc, onSelect, patch }: { doc: Doc; onSelect: (id: string) => void; patch: Patch }) {
  const texts = doc.layers.filter((l): l is TextLayer => l.type === 'text' && !l.hidden)
  if (!texts.length) return null
  return (
    <div className="field quick-words"><span>Words</span>
      {[...texts].sort((a, b) => a.y - b.y).map((l) => (
        <div key={l.id} className="quick-word">
          <textarea className="input" rows={Math.min(3, Math.max(1, l.text.split('\n').length))} value={l.text} aria-label={`Words: ${describe(l)}`}
            onChange={(e) => patch(l.id, { text: e.target.value }, `${l.id}:text`)} />
          <button className="icon-btn" aria-label="Style these words" onClick={() => onSelect(l.id)}><Icon name="text" size={18} /></button>
        </div>
      ))}
    </div>
  )
}

/** The words on a design, read back from its slots, else its biggest texts (biggest = title). */
function wordsOf(d: Doc): { words: ServiceWords; photo: number | null } {
  const texts = d.layers.filter((l): l is TextLayer => l.type === 'text' && !l.hidden && !!l.text.trim() && l.name !== 'Echo')
  const slot = (s: Slot) => texts.find((l) => l.slot === s)?.text.trim() ?? ''
  const rest = texts.filter((l) => !l.slot).sort((a, b) => b.size - a.size)
  const title = slot('title') || rest.shift()?.text.trim() || ''
  const subtitle = slot('subtitle') || rest.shift()?.text.trim() || ''
  const photoLayer = d.layers.find((l) => l.type === 'image' && l.slot === 'photo' && l.media_id > 0) as ImageLayer | undefined
  return { words: { title: title.replace(/\s*\n\s*/g, ' '), subtitle, speaker: slot('speaker'), date: slot('date') }, photo: photoLayer?.media_id ?? d.bg.media_id ?? null }
}

/** Other layouts with the same words, picture and brand kit. Picking one replaces the canvas (Undo goes back). */
function LayoutSwitch({ doc, images, onPick }: { doc: Doc; images: Images; onPick: (d: Doc) => void }) {
  const [open, setOpen] = useState(false)
  const [kit, setKit] = useState<BrandKit | null>(null)
  const [page, setPage] = useState(0)
  useEffect(() => { if (open && !kit) void api.brandKit().then((k) => setKit(k.saved ? k : null)).catch(() => undefined) }, [open, kit])
  const { words, photo } = useMemo(() => wordsOf(doc), [doc])
  const list = useMemo(() => [...TEMPLATES, ...ARTISTIC].filter((t) => t.key !== 'blank'), [])
  const picks = useMemo(() => (open && words.title ? [0, 1, 2, 3].map((i) => list[(page * 4 + i) % list.length]) : []), [open, words.title, list, page])
  const docs = useMemo(() => picks.map((t) => ({ t, d: candidate(t, doc.w, doc.h, words, kit, t.photo === false ? null : photo) })), [picks, doc.w, doc.h, words, kit, photo])
  return (
    <div className="field layout-switch">
      <button className="btn sm block" aria-expanded={open} onClick={() => setOpen((o) => !o)}><Icon name="brush" size={18} />{open ? 'Hide other layouts' : 'Try another layout'}</button>
      {open && (!words.title ? <p className="faint" style={{ margin: 0 }}>Add a title first; the layouts take your words with them.</p> : (
        <>
          <p className="faint" style={{ margin: 0 }}>Same words and picture{kit ? ', in your brand kit' : ''}. Undo goes back.</p>
          <div className="layout-strip">
            {docs.map(({ t, d }) => (
              <button key={t.key} className="layout-pick" onClick={() => onPick(d)} aria-label={`Use the ${t.label} layout`}>
                <Preview doc={d} images={images} /><span>{t.label}</span>
              </button>
            ))}
          </div>
          <button className="btn sm quiet" onClick={() => setPage((p) => p + 1)}>Four more</button>
        </>
      ))}
    </div>
  )
}

function ReadableNote({ hard, on, onFix, onToggle, show }: { hard: Hard[]; on: boolean; onFix: () => void; onToggle: (v: boolean) => void; show: boolean }) {
  if (!show) return null
  return (
    <div className="field">
      {hard.length > 0 && (
        <div className="notice warn" role="status" style={{ alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap' }}>
          <span>{hard.length === 1 ? 'One text is' : `${hard.length} texts are`} hard to read on what's behind {hard.length === 1 ? 'it' : 'them'}.</span>
          <button className="btn sm" onClick={onFix}>Make readable</button>
        </div>
      )}
      <Toggle label="Keep text readable when the background changes" on={on} onChange={onToggle} />
    </div>
  )
}

/** A background picture made by the church's AI pictures service (Settings › AI providers › Pictures). */
function AiBackground({ doc, onUse }: { doc: Doc; onUse: (id: number) => void }) {
  const [open, setOpen] = useState(false)
  const [settings, setSettings] = useState<PictureView | null>(null)
  const [prompt, setPrompt] = useState(blankPicturePrompt)
  const [made, setMade] = useState<Media[]>([])
  const [err, setErr] = useState('')
  const { busy, run } = useDo()
  useEffect(() => {
    if (!open) return
    let active = true
    void api.pictures().then(d => { if (active) setSettings(d) }).catch(() => { if (active) setErr('Could not load picture settings. Close and reopen to try again.') })
    return () => { active = false }
  }, [open])
  const shape = doc.w > doc.h * 1.2 ? 'landscape' : doc.h > doc.w * 1.2 ? 'portrait' : 'square'
  const make = async () => {
    setErr('')
    try { const r = await api.makePictures(pictureRequest(prompt, settings, shape, 2)); setMade(r.items); setSettings(r) } catch (e) { setErr(e instanceof ApiError ? e.message : 'The picture service did not answer') }
  }
  if (!open) return <button className="btn sm quiet" onClick={() => setOpen(true)}><Icon name="spark" size={18} />Make a background with AI</button>
  return (
    <div className="field ai-bg"><span>Make a background with AI</span>
      {settings && !settings.configured && !window.__URPOST_DEMO__ && <p className="faint">An Admin can connect a picture service in Settings › AI providers › Pictures.</p>}
      <PicturePrompt value={prompt} settings={settings} busy={busy} change={next => { if (next.text !== prompt.text || next.brand !== prompt.brand) setMade([]); setPrompt(next) }} />
      <div className="cluster">
        <button type="button" className="btn sm primary" disabled={busy || !canGenerate(prompt, settings, 2)} onClick={() => void run(make)}>{busy ? 'Making…' : 'Make two'}</button>
        <button type="button" className="btn sm quiet" disabled={busy} onClick={() => { setOpen(false); setSettings(null); setErr('') }}>Close</button>
      </div>
      {settings?.configured && <p className="faint">{Math.max(0, settings.monthly_cap - settings.used)} pictures left this month. Each request makes two.</p>}
      {err && <p className="notice bad">{err}</p>}
      {made.length > 0 && (
        <div className="ai-bg-grid">
          {made.map((m) => <button key={m.id} type="button" onClick={() => onUse(m.id)} aria-label="Use this background"><img src={`/api/library/${m.id}/file`} alt={m.title} /></button>)}
        </div>
      )}
    </div>
  )
}
