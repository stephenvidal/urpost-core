/** A design: a background and layers, in the design's own pixels. The same drawing code paints the editor and the
 *  saved picture, so what a person sees is exactly what is saved. */

export type FontKey = 'bricolage' | 'instrument' | 'montserrat' | 'oswald' | 'anton' | 'playfair' | 'vibes'
export const FONTS: { key: FontKey; label: string; family: string; weights: number[] }[] = [
  { key: 'montserrat', label: 'Montserrat', family: 'Montserrat Variable', weights: [400, 700, 900] },
  { key: 'bricolage', label: 'Bricolage', family: 'Bricolage Grotesque Variable', weights: [400, 700, 800] },
  { key: 'instrument', label: 'Instrument Sans', family: 'Instrument Sans Variable', weights: [400, 600, 700] },
  { key: 'anton', label: 'Anton', family: 'Anton', weights: [400] },
  { key: 'oswald', label: 'Oswald', family: 'Oswald Variable', weights: [400, 600, 700] },
  { key: 'playfair', label: 'Playfair Display', family: 'Playfair Display Variable', weights: [400, 700, 900] },
  { key: 'vibes', label: 'Great Vibes', family: 'Great Vibes', weights: [400] },
]
export const fontOf = (k: FontKey) => FONTS.find((f) => f.key === k) ?? FONTS[0]

export type Background = { color: string; media_id?: number | null; dim?: number; zoom?: number; fx?: number; fy?: number }
export type Slot = 'title' | 'subtitle' | 'speaker' | 'date' | 'photo' | 'logo'
export const SLOTS: { key: Slot; label: string; kinds: ('text' | 'image')[] }[] = [
  { key: 'title', label: 'Title', kinds: ['text'] }, { key: 'subtitle', label: 'Subtitle or series', kinds: ['text'] },
  { key: 'speaker', label: 'Speaker', kinds: ['text'] }, { key: 'date', label: 'Date', kinds: ['text'] },
  { key: 'photo', label: 'Photo', kinds: ['image'] }, { key: 'logo', label: 'Logo', kinds: ['image'] },
]
type Base = { id: string; x: number; y: number; opacity: number; hidden?: boolean; name?: string; slot?: Slot }
export type TextLayer = Base & {
  type: 'text'; w: number; text: string; font: FontKey; size: number; weight: number; color: string
  align: 'left' | 'center' | 'right'; line: number; spacing: number; upper: boolean; shadow: boolean; outline: number; outlineColor: string
}
export type ShapeLayer = Base & { type: 'shape'; shape: 'rect' | 'ellipse' | 'fade'; w: number; h: number; fill: string; radius: number; dir: 'left' | 'right' | 'up' | 'down' }
export type ImageLayer = Base & { type: 'image'; media_id: number; w: number; h: number; fit: 'cover' | 'contain'; radius: number; circle: boolean }
export type Layer = TextLayer | ShapeLayer | ImageLayer
export type Doc = { w: number; h: number; bg: Background; layers: Layer[]; builder?: { frame_seconds?: number } }

export const SIZES = [
  { key: 'youtube', label: 'YouTube thumbnail', hint: '1280 × 720', w: 1280, h: 720 },
  { key: 'square', label: 'Square post', hint: '1080 × 1080', w: 1080, h: 1080 },
  { key: 'portrait', label: 'Portrait post', hint: '1080 × 1350', w: 1080, h: 1350 },
  { key: 'story', label: 'Story or Reel', hint: '1080 × 1920', w: 1080, h: 1920 },
] as const

export const SWATCHES = ['#ffffff', '#0d1630', '#15264d', '#e2b45c', '#f6ecd6', '#e0281c', '#2b9660', '#646c82']

let seq = 0
export const newId = () => `l${Date.now().toString(36)}${(seq++).toString(36)}`

export function textLayer(d: Doc, over: Partial<TextLayer> = {}): TextLayer {
  const u = Math.min(d.w, d.h)
  return { id: newId(), type: 'text', x: d.w * 0.1, y: d.h * 0.4, w: d.w * 0.8, text: 'Your words here', font: 'montserrat', size: Math.round(u * 0.1),
    weight: 700, color: '#ffffff', align: 'center', line: 1.1, spacing: 0, upper: false, shadow: false, outline: 0, outlineColor: '#000000', opacity: 1, ...over }
}
export function shapeLayer(d: Doc, shape: ShapeLayer['shape'], over: Partial<ShapeLayer> = {}): ShapeLayer {
  const u = Math.min(d.w, d.h)
  if (shape === 'fade') return { id: newId(), type: 'shape', shape, x: 0, y: 0, w: d.w * 0.7, h: d.h, fill: '#0d1630', radius: 0, dir: 'left', opacity: 0.9, ...over }
  return { id: newId(), type: 'shape', shape, x: d.w / 2 - u * 0.2, y: d.h / 2 - (shape === 'ellipse' ? u * 0.2 : u * 0.06), w: u * 0.4,
    h: shape === 'ellipse' ? u * 0.4 : u * 0.12, fill: '#e2b45c', radius: shape === 'rect' ? Math.round(u * 0.015) : 0, dir: 'left', opacity: 1, ...over }
}
export function imageLayer(d: Doc, media_id: number, natural?: { w: number; h: number }, over: Partial<ImageLayer> = {}): ImageLayer {
  const box = Math.min(d.w, d.h) * 0.4
  const ratio = natural && natural.w && natural.h ? natural.w / natural.h : 1
  const w = ratio >= 1 ? box : box * ratio, h = ratio >= 1 ? box / ratio : box
  return { id: newId(), type: 'image', media_id, x: (d.w - w) / 2, y: (d.h - h) / 2, w, h, fit: 'cover', radius: 0, circle: false, opacity: 1, ...over }
}

/** Fills a template's slots with a service's own words and picture. A slot with no value keeps the template's text.
 *  The background takes the photo when no picture layer is marked as the photo. */
export type SlotValues = Partial<Record<Exclude<Slot, 'photo' | 'logo'>, string>> & { photo?: number | null }
export function fillSlots(d: Doc, v: SlotValues): Doc {
  const hasPhotoLayer = d.layers.some((l) => l.type === 'image' && l.slot === 'photo')
  const photo = v.photo ?? null
  return { ...d, bg: photo && !hasPhotoLayer ? { ...d.bg, media_id: photo } : d.bg, layers: d.layers.map((l) => {
    if (l.type === 'text' && l.slot && l.slot !== undefined && (l.slot as string) in v) { const t = v[l.slot as keyof SlotValues]; return typeof t === 'string' && t ? { ...l, text: t } : l }
    if (l.type === 'image' && l.slot === 'photo' && photo) return { ...l, media_id: photo }
    return l
  }) }
}

/** Puts the church's brand kit on a template: its dark, accent and light colours, its two fonts and its logo.
 *  Only the template's own palette is swapped, so a design a person already made is never touched. */
export type Kit = { colors: { primary: string; accent: string; light: string; dark: string }; heading_font: string; body_font: string; logo_media_id: number | null }
const SWAP: Record<string, keyof Kit['colors']> = { '#15264d': 'primary', '#0d1630': 'dark', '#2b3550': 'dark', '#e2b45c': 'accent', '#f6ecd6': 'light', '#dfe5f5': 'light', '#c9d1e6': 'light' }
const FONT_KEYS = FONTS.map((f) => f.key as string)
export function withKit(d: Doc, kit: Kit | null): Doc {
  if (!kit) return d
  const col = (c: string) => { const k = SWAP[c.toLowerCase()]; return k ? kit.colors[k] : c }
  const font = (f: FontKey): FontKey => {
    const pick = f === 'bricolage' ? kit.heading_font : f === 'instrument' ? kit.body_font : f
    return (FONT_KEYS.includes(pick) ? pick : f) as FontKey
  }
  const out: Doc = { ...d, bg: { ...d.bg, color: col(d.bg.color) }, layers: d.layers.map((l) =>
    l.type === 'text' ? { ...l, color: col(l.color), font: font(l.font), outlineColor: col(l.outlineColor) } : l.type === 'shape' ? { ...l, fill: col(l.fill) } : l) }
  const logoLayer = out.layers.some((l) => l.type === 'image' && l.slot === 'logo')
  if (kit.logo_media_id && logoLayer) out.layers = out.layers.map((l) => (l.type === 'image' && l.slot === 'logo' ? { ...l, media_id: kit.logo_media_id as number } : l))
  else if (kit.logo_media_id) {
    const u = Math.min(d.w, d.h), size = u * 0.14
    out.layers = [...out.layers, imageLayer(out, kit.logo_media_id, { w: 1, h: 1 }, { name: 'Logo', slot: 'logo', x: d.w - size - u * 0.04, y: u * 0.04, w: size, h: size, fit: 'contain' })]
  }
  return out
}

/** Starting points. Everything is placed relative to the size, so each one works on any shape. */
export const TEMPLATES: { key: string; label: string; make: (w: number, h: number) => Doc }[] = [
  { key: 'blank', label: 'Blank', make: (w, h) => ({ w, h, bg: { color: '#15264d' }, layers: [] }) },
  { key: 'core', label: 'Core Build', make: (w, h) => {
    const d: Doc = { w, h, bg: { color: '#15264d', dim: 0.15 }, layers: [] }
    d.layers = [
      shapeLayer(d, 'fade', { w: w * 0.78, h, fill: '#0d1630', dir: 'left', opacity: 0.98 }),
      textLayer(d, { x: w * 0.07, y: h * 0.22, w: w * 0.58, font: 'bricolage', size: Math.min(w, h) * 0.14, weight: 800, text: 'Your title here', align: 'left', color: '#f6ecd6', line: 1.04 }),
      shapeLayer(d, 'rect', { x: w * 0.07, y: h * 0.68, w: w * 0.08, h: Math.max(4, h * 0.008), fill: '#e2b45c' }),
    ]
    return d
  } },
  {
    key: 'title', label: 'Title card', make: (w, h) => {
      const d: Doc = { w, h, bg: { color: '#15264d', dim: 0.35 }, layers: [] }
      const u = Math.min(w, h), tall = h > w
      d.layers = [
        textLayer(d, { y: h * (tall ? 0.36 : 0.26), size: Math.round(u * 0.045), weight: 700, color: '#e2b45c', spacing: 0.25, upper: true, text: 'Sunday service', line: 1.2 }),
        textLayer(d, { y: h * (tall ? 0.41 : 0.36), size: Math.round(u * 0.12), weight: 800, font: 'bricolage', text: 'Walking in the Spirit', shadow: true, line: 1.02 }),
        shapeLayer(d, 'rect', { x: w / 2 - u * 0.06, y: h * (tall ? 0.6 : 0.72), w: u * 0.12, h: Math.max(4, u * 0.008), radius: u * 0.004, fill: '#e2b45c' }),
        textLayer(d, { y: h * (tall ? 0.63 : 0.76), size: Math.round(u * 0.04), weight: 400, font: 'instrument', color: '#dfe5f5', text: 'Bishop Curtis', line: 1.2 }),
      ]
      return d
    },
  },
  {
    key: 'speaker', label: 'Speaker', make: (w, h) => {
      const d: Doc = { w, h, bg: { color: '#2b3550', fx: 0.75 }, layers: [] }
      const u = Math.min(w, h), tall = h > w
      d.layers = tall ? [
        shapeLayer(d, 'fade', { x: 0, y: h * 0.4, w, h: h * 0.6, dir: 'down', fill: '#0d1630', opacity: 0.95 }),
        textLayer(d, { x: w * 0.08, y: h * 0.62, w: w * 0.84, align: 'left', size: Math.round(u * 0.045), color: '#e2b45c', upper: true, spacing: 0.2, text: 'This Sunday', line: 1.2 }),
        textLayer(d, { x: w * 0.08, y: h * 0.67, w: w * 0.84, align: 'left', size: Math.round(u * 0.11), weight: 900, text: 'Walking in the Spirit', line: 1.02 }),
      ] : [
        shapeLayer(d, 'fade', { w: w * 0.68, dir: 'left', fill: '#0d1630', opacity: 0.95 }),
        textLayer(d, { x: w * 0.06, y: h * 0.3, w: w * 0.5, align: 'left', size: Math.round(u * 0.045), color: '#e2b45c', upper: true, spacing: 0.2, text: 'This Sunday', line: 1.2 }),
        textLayer(d, { x: w * 0.06, y: h * 0.39, w: w * 0.5, align: 'left', size: Math.round(u * 0.105), weight: 900, text: 'Walking in the Spirit', line: 1.02 }),
        textLayer(d, { x: w * 0.06, y: h * 0.74, w: w * 0.5, align: 'left', size: Math.round(u * 0.038), weight: 400, font: 'instrument', color: '#c9d1e6', text: 'Bishop Curtis', line: 1.2 }),
      ]
      return d
    },
  },
  {
    key: 'bold', label: 'Bold', make: (w, h) => {
      const d: Doc = { w, h, bg: { color: '#0d1630', dim: 0.45 }, layers: [] }
      const u = Math.min(w, h)
      const label = textLayer(d, { y: h * 0.22, size: Math.round(u * 0.045), font: 'oswald', weight: 600, upper: true, spacing: 0.12, text: 'Live 11 AM', line: 1.25 })
      const lw = u * 0.36, lh = label.size * 1.7
      d.layers = [
        shapeLayer(d, 'rect', { x: (w - lw) / 2, y: label.y - (lh - label.size * 1.25) / 2, w: lw, h: lh, fill: '#e0281c', radius: u * 0.01 }),
        label,
        textLayer(d, { y: h * 0.36, size: Math.round(u * 0.17), font: 'anton', weight: 400, upper: true, text: 'Faith that moves', shadow: true, line: 1.0 }),
      ]
      return d
    },
  },
]

// ---- Drawing --------------------------------------------------------------------------------------------
export type Images = Map<number, HTMLImageElement>
export const fontString = (l: TextLayer) => `${fontOf(l.font).weights.length > 1 ? l.weight : 400} ${l.size}px "${fontOf(l.font).family}"`

/** Words wrapped to the layer's width, keeping the person's own line breaks. */
export function wrap(ctx: CanvasRenderingContext2D, l: TextLayer): string[] {
  ctx.font = fontString(l)
  const text = l.upper ? l.text.toUpperCase() : l.text
  const out: string[] = []
  for (const para of text.split('\n')) {
    const words = para.split(/\s+/).filter(Boolean)
    if (!words.length) { out.push(''); continue }
    let line = words[0]
    for (const w of words.slice(1)) {
      const next = `${line} ${w}`
      if (measure(ctx, next, l) <= l.w) line = next
      else { out.push(line); line = w }
    }
    out.push(line)
  }
  return out
}
const measure = (ctx: CanvasRenderingContext2D, s: string, l: TextLayer) =>
  ctx.measureText(s).width + (l.spacing ? l.spacing * l.size * Math.max(0, [...s].length - 1) : 0)

export const textHeight = (lines: number, l: TextLayer) => Math.max(1, lines) * l.size * l.line

let scratch: CanvasRenderingContext2D | null = null
const measurer = () => (scratch ??= document.createElement('canvas').getContext('2d')!)

/** Where a layer sits, for selecting and dragging it. */
export function box(l: Layer): { x: number; y: number; w: number; h: number } {
  if (l.type !== 'text') return { x: l.x, y: l.y, w: l.w, h: l.h }
  return { x: l.x, y: l.y, w: l.w, h: textHeight(wrap(measurer(), l).length, l) }
}

function rounded(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  r = Math.max(0, Math.min(r, Math.abs(w) / 2, Math.abs(h) / 2))
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.arcTo(x + w, y, x + w, y + h, r)
  ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r)
  ctx.arcTo(x, y, x + w, y, r)
  ctx.closePath()
}

function hexA(hex: string, a: number) {
  const n = parseInt(hex.replace('#', '').padEnd(6, '0').slice(0, 6), 16)
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`
}

/** Draws a picture into a box like CSS object-fit, with a focus point (0..1) and zoom for cover. */
function fitImage(ctx: CanvasRenderingContext2D, img: HTMLImageElement, x: number, y: number, w: number, h: number, fit: 'cover' | 'contain', zoom = 1, fx = 0.5, fy = 0.5) {
  const iw = img.naturalWidth, ih = img.naturalHeight
  if (!iw || !ih) return
  const s = (fit === 'cover' ? Math.max(w / iw, h / ih) : Math.min(w / iw, h / ih)) * (fit === 'cover' ? zoom : 1)
  const dw = iw * s, dh = ih * s
  const dx = fit === 'cover' ? x + (w - dw) * fx : x + (w - dw) / 2
  const dy = fit === 'cover' ? y + (h - dh) * fy : y + (h - dh) / 2
  ctx.drawImage(img, dx, dy, dw, dh)
}

export function render(ctx: CanvasRenderingContext2D, d: Doc, images: Images) {
  ctx.save()
  ctx.clearRect(0, 0, d.w, d.h)
  ctx.fillStyle = d.bg.color || '#000000'
  ctx.fillRect(0, 0, d.w, d.h)
  const bgImg = d.bg.media_id ? images.get(d.bg.media_id) : undefined
  if (bgImg?.complete) fitImage(ctx, bgImg, 0, 0, d.w, d.h, 'cover', d.bg.zoom ?? 1, d.bg.fx ?? 0.5, d.bg.fy ?? 0.5)
  if (d.bg.dim) { ctx.fillStyle = `rgba(0, 0, 0, ${d.bg.dim})`; ctx.fillRect(0, 0, d.w, d.h) }
  for (const l of d.layers) {
    if (l.hidden) continue
    ctx.save()
    ctx.globalAlpha = l.opacity
    if (l.type === 'shape') drawShape(ctx, l)
    else if (l.type === 'image') {
      const img = images.get(l.media_id)
      if (img?.complete) {
        ctx.save()
        if (l.circle) { ctx.beginPath(); ctx.ellipse(l.x + l.w / 2, l.y + l.h / 2, l.w / 2, l.h / 2, 0, 0, Math.PI * 2); ctx.clip() }
        else if (l.radius) { rounded(ctx, l.x, l.y, l.w, l.h, l.radius); ctx.clip() }
        fitImage(ctx, img, l.x, l.y, l.w, l.h, l.fit)
        ctx.restore()
      }
    } else drawText(ctx, l)
    ctx.restore()
  }
  ctx.restore()
}

function drawShape(ctx: CanvasRenderingContext2D, l: ShapeLayer) {
  if (l.shape === 'fade') {
    const [x0, y0, x1, y1] = { left: [l.x, 0, l.x + l.w, 0], right: [l.x + l.w, 0, l.x, 0], up: [0, l.y, 0, l.y + l.h], down: [0, l.y + l.h, 0, l.y] }[l.dir]
    const g = ctx.createLinearGradient(x0, y0, x1, y1)
    g.addColorStop(0, hexA(l.fill, 1))
    g.addColorStop(0.45, hexA(l.fill, 0.85))
    g.addColorStop(1, hexA(l.fill, 0))
    ctx.fillStyle = g
    ctx.fillRect(l.x, l.y, l.w, l.h)
    return
  }
  ctx.fillStyle = l.fill
  if (l.shape === 'ellipse') { ctx.beginPath(); ctx.ellipse(l.x + l.w / 2, l.y + l.h / 2, Math.abs(l.w / 2), Math.abs(l.h / 2), 0, 0, Math.PI * 2); ctx.fill() }
  else { rounded(ctx, l.x, l.y, l.w, l.h, l.radius); ctx.fill() }
}

function drawText(ctx: CanvasRenderingContext2D, l: TextLayer) {
  const lines = wrap(ctx, l)
  ctx.textBaseline = 'middle'
  ctx.lineJoin = 'round'
  const step = l.size * l.line
  lines.forEach((line, i) => {
    const width = measure(ctx, line, l)
    const left = l.align === 'left' ? l.x : l.align === 'right' ? l.x + l.w - width : l.x + (l.w - width) / 2
    const cy = l.y + step * (i + 0.5)
    const paint = (fn: (s: string, x: number, y: number) => void) => {
      if (!l.spacing) { ctx.textAlign = 'left'; fn(line, left, cy); return }
      let x = left
      ctx.textAlign = 'left'
      for (const ch of line) { fn(ch, x, cy); x += ctx.measureText(ch).width + l.spacing * l.size }
    }
    if (l.outline > 0) {
      ctx.strokeStyle = l.outlineColor
      ctx.lineWidth = l.outline * 2
      paint((s, x, y) => ctx.strokeText(s, x, y))
    }
    if (l.shadow) {
      ctx.shadowColor = 'rgba(0, 0, 0, .55)'
      ctx.shadowBlur = l.size * 0.18
      ctx.shadowOffsetY = l.size * 0.05
    }
    ctx.fillStyle = l.color
    paint((s, x, y) => ctx.fillText(s, x, y))
    ctx.shadowColor = 'transparent'
  })
}

/** Fonts a design needs, loaded before drawing (a canvas draws a fallback font otherwise). */
export async function loadFonts(d: Doc) {
  const want = new Set(d.layers.filter((l): l is TextLayer => l.type === 'text').map((l) => fontString({ ...l, size: 40 })))
  await Promise.all([...want].map((f) => document.fonts.load(f).catch(() => [])))
}

/** The finished picture: a JPEG YouTube accepts (under 2 MB), stepping the quality down if it has to. */
export async function exportJpeg(d: Doc, images: Images): Promise<Blob> {
  await loadFonts(d)
  const c = document.createElement('canvas')
  c.width = d.w
  c.height = d.h
  render(c.getContext('2d')!, d, images)
  for (const q of [0.92, 0.85, 0.78, 0.7, 0.6]) {
    const b = await new Promise<Blob | null>((ok) => c.toBlob(ok, 'image/jpeg', q))
    if (b && (b.size < 1.9 * 1024 * 1024 || q === 0.6)) return b
  }
  throw new Error("Couldn't make the picture")
}

export function hit(d: Doc, x: number, y: number): Layer | null {
  for (let i = d.layers.length - 1; i >= 0; i--) {
    const l = d.layers[i]
    if (l.hidden) continue
    const b = box(l)
    const pad = Math.min(d.w, d.h) * 0.01
    if (x >= b.x - pad && x <= b.x + b.w + pad && y >= b.y - pad && y <= b.y + b.h + pad) return l
  }
  return null
}

export function describe(l: Layer): string {
  if (l.name) return l.name
  if (l.type === 'text') return l.text.split('\n')[0].slice(0, 40) || 'Text'
  if (l.type === 'image') return 'Picture'
  return { rect: 'Box', ellipse: 'Circle', fade: 'Fade' }[l.shape]
}
