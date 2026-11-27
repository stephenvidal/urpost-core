import { standIns } from './standins'
import { newId, shapeLayer, textLayer, type Doc, type ImageLayer, type Layer, type ShapeLayer, type Slot, type TextLayer } from './doc'

/** The built-in starting points. Every one is laid out for the four sizes (wide, square, portrait, story), uses only the
 *  palette and fonts the brand kit swaps (navy #15264d, dark #0d1630, gold #e2b45c, light #f6ecd6; heading = Bricolage,
 *  body = Instrument Sans), and tags its words as slots so a service can fill them in. */
export type Template = { key: string; label: string; blurb: string; group?: 'artistic'; /** false: the page is a colour, auto-design keeps the photo out of it */ photo?: boolean; make: (w: number, h: number) => Doc }

const NAVY = '#15264d', DARK = '#0d1630', GOLD = '#e2b45c', LIGHT = '#f6ecd6', MIST = '#dfe5f5'

type Shape = { u: number; wide: boolean; tall: boolean; story: boolean }
const shape = (w: number, h: number): Shape => ({ u: Math.min(w, h), wide: w / h > 1.3, tall: h / w > 1.2, story: h / w > 1.7 })

const text = (d: Doc, slot: Slot | undefined, o: Partial<TextLayer>) => textLayer(d, { slot, ...o })
const rule = (d: Doc, x: number, y: number, o: Partial<ShapeLayer> = {}) =>
  shapeLayer(d, 'rect', { x, y, w: d.w * 0.09, h: Math.max(5, d.h * 0.008), radius: 3, fill: GOLD, ...o })
/** A soft round light that keeps an empty background from looking flat. */
const glow = (d: Doc, cx: number, cy: number, r: number, fill = GOLD, opacity = 0.14) =>
  shapeLayer(d, 'ellipse', { x: cx - r, y: cy - r, w: r * 2, h: r * 2, fill, opacity, name: 'Glow' })

const doc = (w: number, h: number, color: string, dim = 0, more: Partial<Doc['bg']> = {}): Doc => ({ w, h, bg: { color, dim, ...more }, layers: [] })

const blank: Template = { key: 'blank', label: 'Blank', blurb: 'Start from nothing', make: (w, h) => doc(w, h, NAVY) }

/** Photo on the right, the words on a dark panel that fades into it. The everyday service thumbnail. */
const hero: Template = { key: 'hero', label: 'Sermon hero', blurb: 'Photo, title, speaker', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, NAVY, 0.05, { fx: 0.78 })
  const pad = wide ? w * 0.06 : w * 0.08
  d.layers = wide ? [
    shapeLayer(d, 'fade', { w: w * 0.74, fill: DARK, dir: 'left', opacity: 0.97 }),
    text(d, 'subtitle', { x: pad, y: h * 0.17, w: w * 0.52, align: 'left', font: 'instrument', weight: 700, size: u * 0.042, color: GOLD, upper: true, spacing: 0.22, text: standIns.service, line: 1.2 }),
    text(d, 'title', { x: pad, y: h * 0.25, w: w * 0.54, align: 'left', font: 'bricolage', weight: 800, size: u * 0.118, color: LIGHT, text: 'Walking in the Spirit', line: 1.02 }),
    rule(d, pad, h * 0.69),
    text(d, 'speaker', { x: pad, y: h * 0.74, w: w * 0.5, align: 'left', font: 'instrument', weight: 600, size: u * 0.052, color: MIST, text: standIns.speaker, line: 1.2 }),
    text(d, 'date', { x: pad, y: h * 0.82, w: w * 0.5, align: 'left', font: 'instrument', weight: 400, size: u * 0.038, color: GOLD, text: standIns.when, line: 1.2 }),
  ] : [
    shapeLayer(d, 'fade', { x: 0, y: h * (tall ? 0.38 : 0.32), w, h: h * (tall ? 0.62 : 0.68), fill: DARK, dir: 'down', opacity: 0.97 }),
    text(d, 'subtitle', { x: pad, y: h * (tall ? 0.6 : 0.5), w: w - pad * 2, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.22, text: standIns.service, line: 1.2 }),
    text(d, 'title', { x: pad, y: h * (tall ? 0.65 : 0.56), w: w - pad * 2, align: 'left', font: 'bricolage', weight: 800, size: u * 0.105, color: LIGHT, text: 'Walking in the Spirit', line: 1.02 }),
    rule(d, pad, h * (tall ? 0.855 : 0.81)),
    text(d, 'speaker', { x: pad, y: h * (tall ? 0.88 : 0.86), w: w * 0.55, align: 'left', font: 'instrument', weight: 600, size: u * 0.045, color: MIST, text: standIns.speaker, line: 1.2 }),
    text(d, 'date', { x: w * 0.5, y: h * (tall ? 0.88 : 0.86), w: w * 0.42, align: 'right', font: 'instrument', weight: 400, size: u * 0.04, color: GOLD, text: standIns.when, line: 1.2 }),
  ]
  return d
} }

/** Everything centred over a dimmed picture. Calm, works with any photo. */
const centered: Template = { key: 'centered', label: 'Centred title', blurb: 'Title over a dimmed photo', make: (w, h) => {
  const { u, tall } = shape(w, h), d = doc(w, h, NAVY, 0.42)
  d.layers = [
    glow(d, w / 2, h * 0.5, u * 0.4, GOLD, 0.05),
    text(d, 'subtitle', { y: h * (tall ? 0.34 : 0.24), size: u * 0.042, font: 'instrument', weight: 700, color: GOLD, upper: true, spacing: 0.3, text: standIns.service, line: 1.2 }),
    text(d, 'title', { x: w * 0.08, w: w * 0.84, y: h * (tall ? 0.39 : 0.32), size: u * (tall ? 0.115 : 0.125), font: 'bricolage', weight: 800, color: LIGHT, shadow: true, text: 'Walking in the Spirit', line: 1.02 }),
    rule(d, w / 2 - w * 0.045, h * (tall ? 0.63 : 0.7)),
    text(d, 'speaker', { y: h * (tall ? 0.66 : 0.75), size: u * 0.048, font: 'instrument', weight: 600, color: MIST, text: standIns.speaker, line: 1.2 }),
    text(d, 'date', { y: h * (tall ? 0.71 : 0.83), size: u * 0.036, font: 'instrument', weight: 400, color: GOLD, upper: true, spacing: 0.18, text: standIns.when, line: 1.2 }),
  ]
  return d
} }

/** The series name is the headline; the week's message is smaller. For a run of weeks that should look like one set. */
const series: Template = { key: 'series', label: 'Series banner', blurb: 'Series name first, the week under it', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, DARK, 0.3, { fx: 0.5 })
  const pad = w * 0.07
  d.layers = [
    shapeLayer(d, 'fade', { x: 0, y: 0, w, h: h * 0.62, fill: DARK, dir: 'up', opacity: 0.96 }),
    shapeLayer(d, 'fade', { x: 0, y: h * 0.4, w, h: h * 0.6, fill: DARK, dir: 'down', opacity: 0.98 }),
    text(d, undefined, { x: pad, y: h * 0.07, w: w - pad * 2, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.3, text: 'Series', name: 'Label', line: 1.2 }),
    text(d, 'subtitle', { x: pad, y: h * (wide ? 0.19 : 0.15), w: w - pad * 2, align: 'left', font: 'anton', weight: 400, size: u * (wide ? 0.17 : 0.15), color: LIGHT, upper: true, text: 'Living by faith', line: 0.98, name: 'Series name' }),
    rule(d, pad, h * (tall ? 0.69 : 0.66), { w: w * 0.12 }),
    text(d, 'title', { x: pad, y: h * (tall ? 0.73 : 0.7), w: w * 0.84, align: 'left', font: 'bricolage', weight: 700, size: u * (wide ? 0.07 : 0.062), color: MIST, text: 'Part 3: Walking in the Spirit', line: 1.08 }),
    text(d, 'date', { x: pad, y: h * (tall ? 0.9 : wide ? 0.89 : 0.91), w: w * 0.5, align: 'left', font: 'instrument', weight: 600, size: u * 0.036, color: GOLD, upper: true, spacing: 0.16, text: 'Nov 30', line: 1.2 }),
  ]
  return d
} }

/** One line worth sharing, in a serif, with who said it. */
const quote: Template = { key: 'quote', label: 'Quote card', blurb: 'A pull quote with the speaker', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, NAVY, 0.6)
  const pad = w * 0.1
  d.layers = [
    glow(d, w * 0.9, h * 0.1, u * 0.5, GOLD, 0.12),
    text(d, undefined, { x: pad, y: h * (wide ? 0.06 : 0.12), w: u * 0.3, align: 'left', font: 'playfair', weight: 900, size: u * (wide ? 0.42 : 0.3), color: GOLD, text: '“', line: 1, name: 'Quote mark', opacity: 0.9 }),
    text(d, 'title', { x: pad, y: h * (wide ? 0.3 : tall ? 0.3 : 0.32), w: w - pad * 2, align: 'left', font: 'playfair', weight: 700, size: u * (wide ? 0.075 : 0.07), color: LIGHT, text: 'God is not finished with you yet.', line: 1.2 }),
    rule(d, pad, h * (wide ? 0.76 : tall ? 0.7 : 0.74)),
    text(d, 'speaker', { x: pad, y: h * (wide ? 0.8 : tall ? 0.74 : 0.79), w: w * 0.6, align: 'left', font: 'instrument', weight: 700, size: u * 0.042, color: GOLD, upper: true, spacing: 0.18, text: standIns.speaker, line: 1.2 }),
    text(d, 'subtitle', { x: pad, y: h * (wide ? 0.87 : tall ? 0.78 : 0.86), w: w * 0.7, align: 'left', font: 'instrument', weight: 400, size: u * 0.034, color: MIST, text: 'Walking in the Spirit', line: 1.2 }),
  ]
  return d
} }

/** A live promo. The red LIVE chip and a heavy condensed title read from a phone-feed distance. */
const live: Template = { key: 'live', label: 'Live now', blurb: 'Red LIVE chip, big condensed title', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, DARK, 0.5)
  const chipH = u * 0.075, chipW = u * 0.26, cy = h * (wide ? 0.14 : tall ? 0.2 : 0.16)
  d.layers = [
    shapeLayer(d, 'fade', { x: 0, y: h * 0.25, w, h: h * 0.75, fill: DARK, dir: 'down', opacity: 0.92 }),
    shapeLayer(d, 'rect', { x: w * 0.07, y: cy, w: chipW, h: chipH, fill: '#e0281c', radius: chipH / 2 }),
    shapeLayer(d, 'ellipse', { x: w * 0.07 + chipH * 0.35, y: cy + chipH * 0.3, w: chipH * 0.4, h: chipH * 0.4, fill: '#ffffff' }),
    text(d, undefined, { x: w * 0.07 + chipH * 0.8, y: cy, w: chipW - chipH, align: 'center', font: 'oswald', weight: 700, size: chipH * 0.55, color: '#ffffff', upper: true, spacing: 0.12, text: 'Live', line: 1.8, name: 'Live label' }),
    text(d, 'title', { x: w * 0.07, y: h * (wide ? 0.4 : tall ? 0.46 : 0.45), w: w * 0.86, align: 'left', font: 'anton', weight: 400, size: u * (wide ? 0.2 : 0.16), color: '#ffffff', upper: true, shadow: true, text: 'Faith that moves', line: 1.0 }),
    text(d, 'date', { x: w * 0.07, y: h * (wide ? 0.82 : tall ? 0.78 : 0.82), w: w * 0.7, align: 'left', font: 'oswald', weight: 600, size: u * 0.06, color: GOLD, upper: true, spacing: 0.1, text: standIns.today, line: 1.2 }),
    text(d, 'speaker', { x: w * 0.07, y: h * (wide ? 0.9 : tall ? 0.83 : 0.9), w: w * 0.7, align: 'left', font: 'instrument', weight: 600, size: u * 0.04, color: MIST, text: standIns.speaker, line: 1.2 }),
  ]
  return d
} }

/** Half photo, half colour. The cleanest layout for a face. */
const split: Template = { key: 'split', label: 'Split panel', blurb: 'Photo on one side, words on colour', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, NAVY, 0, { fx: 0.5 })
  if (wide) {
    d.layers = [
      shapeLayer(d, 'rect', { x: 0, y: 0, w: w * 0.5, h, fill: NAVY, radius: 0 }),
      shapeLayer(d, 'rect', { x: w * 0.5 - 6, y: 0, w: 12, h, fill: GOLD, radius: 0 }),
      text(d, 'subtitle', { x: w * 0.06, y: h * 0.2, w: w * 0.38, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.22, text: standIns.service, line: 1.2 }),
      text(d, 'title', { x: w * 0.06, y: h * 0.28, w: w * 0.4, align: 'left', font: 'bricolage', weight: 800, size: u * 0.104, color: LIGHT, text: 'Walking in the Spirit', line: 1.04 }),
      text(d, 'speaker', { x: w * 0.06, y: h * 0.76, w: w * 0.4, align: 'left', font: 'instrument', weight: 600, size: u * 0.05, color: MIST, text: standIns.speaker, line: 1.2 }),
      text(d, 'date', { x: w * 0.06, y: h * 0.84, w: w * 0.4, align: 'left', font: 'instrument', weight: 400, size: u * 0.036, color: GOLD, text: standIns.when, line: 1.2 }),
    ]
  } else {
    const ph = h * (tall ? 0.52 : 0.55)
    d.layers = [
      shapeLayer(d, 'rect', { x: 0, y: ph, w, h: h - ph, fill: NAVY, radius: 0 }),
      shapeLayer(d, 'rect', { x: 0, y: ph - 6, w, h: 12, fill: GOLD, radius: 0 }),
      text(d, 'subtitle', { x: w * 0.08, y: ph + h * 0.04, w: w * 0.84, align: 'left', font: 'instrument', weight: 700, size: u * 0.036, color: GOLD, upper: true, spacing: 0.22, text: standIns.service, line: 1.2 }),
      text(d, 'title', { x: w * 0.08, y: ph + h * 0.085, w: w * 0.84, align: 'left', font: 'bricolage', weight: 800, size: u * 0.085, color: LIGHT, text: 'Walking in the Spirit', line: 1.04 }),
      text(d, 'speaker', { x: w * 0.08, y: h * (tall ? 0.9 : 0.9), w: w * 0.5, align: 'left', font: 'instrument', weight: 600, size: u * 0.04, color: MIST, text: standIns.speaker, line: 1.2 }),
      text(d, 'date', { x: w * 0.5, y: h * (tall ? 0.9 : 0.9), w: w * 0.42, align: 'right', font: 'instrument', weight: 400, size: u * 0.036, color: GOLD, text: 'Nov 30', line: 1.2 }),
    ]
  }
  return d
} }

/** A scripture on a calm light page. Printed-card feel; no photo needed. */
const verse: Template = { key: 'verse', label: 'Scripture', photo: false, blurb: 'A verse on a warm light page', make: (w, h) => {
  const { u, wide } = shape(w, h), d = doc(w, h, LIGHT, 0)
  d.layers = [
    shapeLayer(d, 'rect', { x: u * 0.045, y: u * 0.045, w: w - u * 0.09, h: Math.max(3, u * 0.004), fill: GOLD, radius: 0 }),
    shapeLayer(d, 'rect', { x: u * 0.045, y: h - u * 0.045 - Math.max(3, u * 0.004), w: w - u * 0.09, h: Math.max(3, u * 0.004), fill: GOLD, radius: 0 }),
    text(d, 'subtitle', { y: h * (wide ? 0.16 : 0.2), size: u * 0.038, font: 'instrument', weight: 700, color: GOLD, upper: true, spacing: 0.3, text: 'Scripture', line: 1.2 }),
    text(d, 'title', { x: w * 0.12, w: w * 0.76, y: h * (wide ? 0.3 : 0.31), size: u * (wide ? 0.077 : 0.07), font: 'playfair', weight: 700, color: NAVY, text: 'For I know the plans I have for you.', line: 1.2 }),
    text(d, 'speaker', { y: h * (wide ? 0.78 : 0.7), size: u * 0.042, font: 'instrument', weight: 700, color: NAVY, upper: true, spacing: 0.2, text: 'Jeremiah 29:11', line: 1.2 }),
    text(d, 'date', { y: h * (wide ? 0.85 : 0.76), size: u * 0.032, font: 'instrument', weight: 400, color: '#646c82', text: 'Nov 30', line: 1.2 }),
  ]
  return d
} }

/** An invitation or announcement: the date is the hero. */
const invite: Template = { key: 'invite', label: 'Invitation', blurb: 'Big date, what and where', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, NAVY, 0.25)
  const big = u * (wide ? 0.34 : 0.3)
  d.layers = wide ? [
    glow(d, w * 0.85, h * 0.3, u * 0.5, GOLD, 0.1),
    shapeLayer(d, 'fade', { w: w * 0.9, fill: DARK, dir: 'left', opacity: 0.9 }),
    text(d, 'subtitle', { x: w * 0.06, y: h * 0.14, w: w * 0.5, align: 'left', font: 'instrument', weight: 700, size: u * 0.042, color: GOLD, upper: true, spacing: 0.24, text: "You're invited", line: 1.2 }),
    text(d, 'date', { x: w * 0.06, y: h * 0.23, w: w * 0.6, align: 'left', font: 'anton', weight: 400, size: big, color: LIGHT, upper: true, text: 'Dec 14', line: 1 }),
    text(d, 'title', { x: w * 0.06, y: h * 0.66, w: w * 0.6, align: 'left', font: 'bricolage', weight: 800, size: u * 0.076, color: '#ffffff', text: 'Christmas Celebration', line: 1.04 }),
    text(d, 'speaker', { x: w * 0.06, y: h * 0.86, w: w * 0.6, align: 'left', font: 'instrument', weight: 400, size: u * 0.038, color: MIST, text: '6 PM · Main sanctuary', line: 1.2 }),
  ] : [
    glow(d, w * 0.5, h * 0.3, u * 0.5, GOLD, 0.1),
    shapeLayer(d, 'fade', { x: 0, y: 0, w, h, fill: DARK, dir: 'down', opacity: 0.55 }),
    text(d, 'subtitle', { y: h * (tall ? 0.16 : 0.12), size: u * 0.04, font: 'instrument', weight: 700, color: GOLD, upper: true, spacing: 0.26, text: "You're invited", line: 1.2 }),
    text(d, 'date', { y: h * (tall ? 0.23 : 0.2), size: big, font: 'anton', weight: 400, color: LIGHT, upper: true, text: 'Dec 14', line: 1 }),
    rule(d, w / 2 - w * 0.05, h * (tall ? 0.52 : 0.6), { w: w * 0.1 }),
    text(d, 'title', { x: w * 0.08, w: w * 0.84, y: h * (tall ? 0.56 : 0.64), size: u * 0.085, font: 'bricolage', weight: 800, color: '#ffffff', text: 'Christmas Celebration', line: 1.04 }),
    text(d, 'speaker', { y: h * (tall ? 0.78 : 0.86), size: u * 0.04, font: 'instrument', weight: 400, color: MIST, text: '6 PM · Main sanctuary', line: 1.2 }),
  ]
  return d
} }

/** A full photo with a name strip along the bottom, like a broadcast lower third. */
const lower: Template = { key: 'lower', label: 'Lower third', blurb: 'Full photo, a name strip along the bottom', make: (w, h) => {
  const { u, wide, tall } = shape(w, h), d = doc(w, h, DARK, 0)
  const sh = h * (wide ? 0.26 : tall ? 0.2 : 0.22), y0 = h - sh - h * (wide ? 0.07 : 0.06), pad = w * 0.045
  d.layers = [
    shapeLayer(d, 'fade', { x: 0, y: h * 0.45, w, h: h * 0.55, fill: DARK, dir: 'down', opacity: 0.75 }),
    shapeLayer(d, 'rect', { x: pad, y: y0, w: w - pad * 2, h: sh, fill: NAVY, radius: u * 0.012, opacity: 0.94 }),
    shapeLayer(d, 'rect', { x: pad, y: y0, w: Math.max(8, u * 0.014), h: sh, fill: GOLD, radius: 0 }),
    text(d, 'subtitle', { x: pad * 2, y: y0 + sh * 0.1, w: w - pad * 4, align: 'left', font: 'instrument', weight: 700, size: u * 0.032, color: GOLD, upper: true, spacing: 0.2, text: `${standIns.service} · ${standIns.whenShort}`, line: 1.2 }),
    text(d, 'title', { x: pad * 2, y: y0 + sh * 0.3, w: w - pad * 4, align: 'left', font: 'bricolage', weight: 800, size: u * (wide ? 0.07 : 0.062), color: LIGHT, text: 'Walking in the Spirit', line: 1.04 }),
    text(d, 'speaker', { x: pad * 2, y: y0 + sh * 0.72, w: w - pad * 4, align: 'left', font: 'instrument', weight: 600, size: u * 0.037, color: MIST, text: standIns.speaker, line: 1.2 }),
  ]
  return d
} }

export const TEMPLATES: Template[] = [blank, hero, centered, series, quote, live, split, verse, invite, lower]


// ---- Artistic set ---------------------------------------------------------------------------------------
// Bolder layouts: framed photos, outline type, script and serif pairs, colour blocks. Same rules as above.

const CLEAR = 'rgba(0, 0, 0, 0)'
/** A picture frame that a service's photo fills. Empty (media 0), it shows the soft block behind it. */
function frame(d: Doc, x: number, y: number, w: number, h: number, o: { circle?: boolean; radius?: number; tone?: string } = {}): Layer[] {
  const back = o.circle
    ? shapeLayer(d, 'ellipse', { x: x + 1, y: y + 1, w: w - 2, h: h - 2, fill: o.tone ?? '#646c82', opacity: 0.45, name: 'Photo frame' })
    : shapeLayer(d, 'rect', { x: x + 1, y: y + 1, w: w - 2, h: h - 2, fill: o.tone ?? '#646c82', radius: o.radius ?? 0, opacity: 0.45, name: 'Photo frame' })
  const pic: ImageLayer = { id: newId(), type: 'image', media_id: 0, x, y, w, h, fit: 'cover', radius: o.radius ?? 0, circle: !!o.circle, opacity: 1, slot: 'photo', name: 'Photo' }
  return [back, pic]
}
const border = (d: Doc, inset: number, t: number, fill: string, opacity = 1): ShapeLayer[] => [
  shapeLayer(d, 'rect', { x: inset, y: inset, w: d.w - inset * 2, h: t, fill, radius: 0, opacity }),
  shapeLayer(d, 'rect', { x: inset, y: d.h - inset - t, w: d.w - inset * 2, h: t, fill, radius: 0, opacity }),
  shapeLayer(d, 'rect', { x: inset, y: inset, w: t, h: d.h - inset * 2, fill, radius: 0, opacity }),
  shapeLayer(d, 'rect', { x: d.w - inset - t, y: inset, w: t, h: d.h - inset * 2, fill, radius: 0, opacity }),
]

/** A magazine page: framed photo, a heavy serif headline, thin rules. */
const editorial: Template = { key: 'editorial', label: 'Editorial', group: 'artistic', photo: false, blurb: 'Magazine page, framed photo', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, LIGHT)
  const pad = u * 0.07, hair = Math.max(2, u * 0.003)
  if (wide) {
    d.layers = [
      ...frame(d, w * 0.55, pad, w * 0.45 - pad, h - pad * 2),
      text(d, 'subtitle', { x: pad, y: pad, w: w * 0.44, align: 'left', font: 'instrument', weight: 700, size: u * 0.034, color: NAVY, upper: true, spacing: 0.24, text: standIns.service, line: 1.2 }),
      shapeLayer(d, 'rect', { x: pad, y: pad + u * 0.065, w: w * 0.44, h: hair, fill: NAVY, radius: 0 }),
      text(d, 'title', { x: pad, y: h * 0.22, w: w * 0.44, align: 'left', font: 'playfair', weight: 900, size: u * 0.15, color: NAVY, text: 'Walking in the Spirit', line: 1.0 }),
      shapeLayer(d, 'rect', { x: pad, y: h * 0.76, w: w * 0.44, h: hair, fill: NAVY, radius: 0 }),
      text(d, 'speaker', { x: pad, y: h * 0.79, w: w * 0.3, align: 'left', font: 'instrument', weight: 700, size: u * 0.036, color: NAVY, upper: true, spacing: 0.16, text: standIns.speaker, line: 1.2 }),
      text(d, 'date', { x: pad + w * 0.24, y: h * 0.79, w: w * 0.2, align: 'right', font: 'playfair', weight: 700, size: u * 0.036, color: GOLD, text: 'Nov 30', line: 1.2 }),
    ]
  } else {
    const ph = h * (tall ? 0.56 : 0.38)
    d.layers = [
      text(d, 'subtitle', { x: pad, y: pad, w: w - pad * 2, align: 'left', font: 'instrument', weight: 700, size: u * 0.032, color: NAVY, upper: true, spacing: 0.24, text: standIns.service, line: 1.2 }),
      text(d, 'date', { x: pad, y: pad, w: w - pad * 2, align: 'right', font: 'playfair', weight: 700, size: u * 0.034, color: GOLD, text: 'Nov 30', line: 1.2 }),
      shapeLayer(d, 'rect', { x: pad, y: pad + u * 0.06, w: w - pad * 2, h: hair, fill: NAVY, radius: 0 }),
      ...frame(d, pad, pad + u * 0.1, w - pad * 2, ph),
      text(d, 'title', { x: pad, y: pad + u * 0.1 + ph + u * 0.05, w: w - pad * 2, align: 'left', font: 'playfair', weight: 900, size: u * (tall ? 0.13 : 0.105), color: NAVY, text: 'Walking in the Spirit', line: 1.0 }),
      shapeLayer(d, 'rect', { x: pad, y: h - pad - u * 0.075, w: w - pad * 2, h: hair, fill: NAVY, radius: 0 }),
      text(d, 'speaker', { x: pad, y: h - pad - u * 0.05, w: w - pad * 2, align: 'left', font: 'instrument', weight: 700, size: u * 0.034, color: NAVY, upper: true, spacing: 0.16, text: standIns.speaker, line: 1.2 }),
    ]
  }
  return d
} }

/** A flowing script line over spaced serif capitals. Elegant, for special services. */
const script: Template = { key: 'script', label: 'Script & serif', group: 'artistic', blurb: 'Handwritten line over serif capitals', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, DARK, 0.62)
  const mid = h * (wide ? 0.42 : tall ? 0.44 : 0.4)
  d.layers = [
    ...border(d, u * 0.04, Math.max(2, u * 0.003), GOLD, 0.7),
    text(d, 'subtitle', { x: w * 0.03, w: w * 0.94, y: mid - u * (tall ? 0.24 : 0.2), font: 'vibes', weight: 400, size: u * (tall ? 0.16 : 0.15), color: GOLD, text: standIns.service, line: 1.1 }),
    text(d, 'title', { x: w * 0.08, w: w * 0.84, y: mid - u * 0.01, font: 'playfair', weight: 700, size: u * (wide ? 0.085 : tall ? 0.1 : 0.08), color: LIGHT, upper: true, spacing: 0.08, text: 'Walking in the Spirit', line: 1.12 }),
    shapeLayer(d, 'rect', { x: w / 2 - u * 0.2, y: mid + u * (wide ? 0.25 : tall ? 0.36 : 0.3), w: u * 0.4, h: Math.max(2, u * 0.003), fill: GOLD, radius: 0 }),
    text(d, 'speaker', { y: mid + u * (wide ? 0.29 : tall ? 0.41 : 0.34), font: 'instrument', weight: 600, size: u * (tall ? 0.042 : 0.036), color: MIST, upper: true, spacing: 0.3, text: standIns.speaker, line: 1.2 }),
    text(d, 'date', { y: mid + u * (wide ? 0.35 : tall ? 0.48 : 0.4), font: 'playfair', weight: 400, size: u * (tall ? 0.042 : 0.036), color: GOLD, text: 'November 30', line: 1.2 }),
  ]
  return d
} }

/** The title repeated in outline above itself, like an echo. Loud and modern. */
const echo: Template = { key: 'echo', label: 'Echo', group: 'artistic', blurb: 'Outlined title echoing above itself', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, NAVY, 0.6)
  const size = u * (wide ? 0.15 : tall ? 0.14 : 0.12), lines = tall ? 2 : 1, step = size * lines * 0.98
  const base = wide ? h * 0.56 : tall ? h * 0.6 : h - u * 0.5
  const copy = (y: number, opacity: number, solid: boolean) => text(d, 'title', { x: w * 0.07, y, w: w * 0.86, align: 'left', font: 'anton', weight: 400, size, upper: true, line: 0.98,
    text: 'Faith that moves', color: solid ? LIGHT : CLEAR, outline: solid ? 0 : Math.max(1.5, u * 0.0025), outlineColor: solid ? '#000000' : GOLD, opacity, name: solid ? 'Title' : 'Echo' })
  d.layers = [
    shapeLayer(d, 'fade', { x: 0, y: h * 0.3, w, h: h * 0.7, fill: DARK, dir: 'down', opacity: 0.9 }),
    copy(base - step * 2, 0.35, false),
    copy(base - step, 0.7, false),
    copy(base, 1, true),
    shapeLayer(d, 'rect', { x: w * 0.07, y: base + step + u * 0.04, w: u * 0.1, h: Math.max(5, u * 0.008), fill: GOLD, radius: 0 }),
    text(d, 'speaker', { x: w * 0.07, y: base + step + u * 0.07, w: w * 0.6, align: 'left', font: 'instrument', weight: 600, size: u * 0.042, color: MIST, text: standIns.speaker, line: 1.2 }),
    text(d, 'date', { x: w * 0.53, y: base + step + u * 0.07, w: w * 0.4, align: 'right', font: 'oswald', weight: 600, size: u * 0.042, color: GOLD, upper: true, spacing: 0.1, text: 'Nov 30', line: 1.2 }),
  ]
  return d
} }

/** A round portrait with a gold ring and a glow behind it. */
const halo: Template = { key: 'halo', label: 'Halo', group: 'artistic', photo: false, blurb: 'Round portrait with a gold ring', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, DARK)
  const r = wide ? h * 0.33 : w * (tall ? 0.36 : 0.2), ring = Math.max(6, u * 0.012)
  const cx = wide ? w * 0.27 : w / 2, cy = wide ? h / 2 : h * (tall ? 0.33 : 0.28)
  const tx = wide ? w * 0.5 : w * 0.08, tw = wide ? w * 0.44 : w * 0.84, al = wide ? 'left' : 'center'
  const ty = wide ? h * 0.24 : cy + r + u * (tall ? 0.14 : 0.06)
  d.layers = [
    glow(d, cx, cy, r * 1.9, GOLD, 0.08),
    glow(d, cx, cy, r * 1.4, GOLD, 0.1),
    shapeLayer(d, 'ellipse', { x: cx - r - ring * 2, y: cy - r - ring * 2, w: (r + ring * 2) * 2, h: (r + ring * 2) * 2, fill: GOLD, name: 'Ring' }),
    shapeLayer(d, 'ellipse', { x: cx - r - ring, y: cy - r - ring, w: (r + ring) * 2, h: (r + ring) * 2, fill: DARK, name: 'Ring gap' }),
    ...frame(d, cx - r, cy - r, r * 2, r * 2, { circle: true }),
    text(d, 'subtitle', { x: tx, y: ty, w: tw, align: al, font: 'instrument', weight: 700, size: u * 0.038, color: GOLD, upper: true, spacing: 0.26, text: standIns.service, line: 1.2 }),
    text(d, 'title', { x: tx, y: ty + u * 0.07, w: tw, align: al, font: 'bricolage', weight: 800, size: u * (wide ? 0.105 : tall ? 0.115 : 0.095), color: LIGHT, text: 'Walking in the Spirit', line: 1.03 }),
    text(d, 'speaker', { x: tx, y: ty + u * (wide ? 0.36 : tall ? 0.4 : 0.32), w: tw, align: al, font: 'instrument', weight: 600, size: u * 0.042, color: MIST, text: `${standIns.speaker} · ${standIns.whenShort}`, line: 1.2 }),
  ]
  return d
} }

/** A gig poster: tinted photo, a frame line, a pill label and a heavy headline at the foot. */
const poster: Template = { key: 'poster', label: 'Poster', group: 'artistic', blurb: 'Tinted photo, frame line, giant headline', make: (w, h) => {
  const { u, wide } = shape(w, h), d = doc(w, h, NAVY, 0.15)
  const inset = u * 0.045, pillH = u * 0.07
  d.layers = [
    shapeLayer(d, 'rect', { x: 0, y: 0, w, h, fill: NAVY, radius: 0, opacity: 0.5, name: 'Tint' }),
    shapeLayer(d, 'fade', { x: 0, y: h * 0.35, w, h: h * 0.65, fill: DARK, dir: 'down', opacity: 0.95 }),
    ...border(d, inset, Math.max(3, u * 0.004), LIGHT, 0.85),
    shapeLayer(d, 'rect', { x: inset * 2, y: inset * 2, w: u * 0.34, h: pillH, fill: GOLD, radius: pillH / 2 }),
    text(d, 'subtitle', { x: inset * 2, y: inset * 2 + pillH * 0.18, w: u * 0.34, font: 'oswald', weight: 700, size: pillH * 0.45, color: DARK, upper: true, spacing: 0.14, text: standIns.service, line: 1.4 }),
    text(d, 'date', { x: w * 0.5, y: inset * 2 + pillH * 0.12, w: w * 0.5 - inset * 2, align: 'right', font: 'oswald', weight: 700, size: u * 0.05, color: LIGHT, upper: true, spacing: 0.08, text: standIns.when, line: 1.2 }),
    text(d, 'title', { x: inset * 2, y: h * (wide ? 0.43 : 0.5), w: w - inset * 4, align: 'left', font: 'anton', weight: 400, size: u * (wide ? 0.19 : 0.17), color: '#ffffff', upper: true, text: 'Faith that moves', line: 0.95 }),
    text(d, 'speaker', { x: inset * 2, y: h - inset * 2 - u * 0.05, w: w - inset * 4, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.2, text: standIns.speaker, line: 1.2 }),
  ]
  return d
} }

/** Swiss colour blocks: a navy block for the words, a gold block for the date, the photo in the rest. */
const blocks: Template = { key: 'blocks', label: 'Colour blocks', group: 'artistic', blurb: 'Bold blocks of brand colour around a photo', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, '#2b3550', 0, { fx: 0.7 })
  if (wide) {
    d.layers = [
      shapeLayer(d, 'rect', { x: 0, y: 0, w: w * 0.56, h, fill: NAVY, radius: 0 }),
      shapeLayer(d, 'rect', { x: w * 0.56, y: h * 0.64, w: w * 0.44, h: h * 0.36, fill: GOLD, radius: 0 }),
      text(d, 'subtitle', { x: w * 0.06, y: h * 0.12, w: w * 0.46, align: 'left', font: 'instrument', weight: 700, size: u * 0.036, color: GOLD, upper: true, spacing: 0.24, text: standIns.service, line: 1.2 }),
      text(d, 'title', { x: w * 0.06, y: h * 0.22, w: w * 0.46, align: 'left', font: 'bricolage', weight: 800, size: u * 0.12, color: LIGHT, text: 'Walking in the Spirit', line: 1.0 }),
      text(d, 'speaker', { x: w * 0.06, y: h * 0.82, w: w * 0.46, align: 'left', font: 'instrument', weight: 600, size: u * 0.042, color: MIST, text: standIns.speaker, line: 1.2 }),
      text(d, 'date', { x: w * 0.6, y: h * 0.69, w: w * 0.36, align: 'left', font: 'anton', weight: 400, size: u * 0.15, color: DARK, upper: true, text: 'Nov 30', line: 1.0 }),
    ]
  } else {
    const top = h * (tall ? 0.5 : 0.42)
    d.layers = [
      shapeLayer(d, 'rect', { x: 0, y: top, w, h: h - top, fill: NAVY, radius: 0 }),
      shapeLayer(d, 'rect', { x: 0, y: top - u * 0.16, w: w * 0.5, h: u * 0.16, fill: GOLD, radius: 0 }),
      text(d, 'date', { x: w * 0.06, y: top - u * 0.145, w: w * 0.42, align: 'left', font: 'anton', weight: 400, size: u * 0.12, color: DARK, upper: true, text: 'Nov 30', line: 1.0 }),
      text(d, 'subtitle', { x: w * 0.07, y: top + u * 0.07, w: w * 0.86, align: 'left', font: 'instrument', weight: 700, size: u * 0.036, color: GOLD, upper: true, spacing: 0.24, text: standIns.service, line: 1.2 }),
      text(d, 'title', { x: w * 0.07, y: top + u * 0.14, w: w * 0.86, align: 'left', font: 'bricolage', weight: 800, size: u * (tall ? 0.14 : 0.12), color: LIGHT, text: 'Walking in the Spirit', line: 1.0 }),
      text(d, 'speaker', { x: w * 0.07, y: h - u * 0.12, w: w * 0.86, align: 'left', font: 'instrument', weight: 600, size: u * 0.042, color: MIST, text: standIns.speaker, line: 1.2 }),
    ]
  }
  return d
} }

/** A sunrise of soft light on deep navy, with a serif title. Quiet and worshipful; no photo. */
const sunrise: Template = { key: 'sunrise', label: 'Sunrise', group: 'artistic', photo: false, blurb: 'Soft rising light, serif title', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, DARK)
  const cx = w / 2, cy = h * (wide ? 1.02 : 0.95)
  d.layers = [
    ...Array.from({ length: 14 }, (_, i) => glow(d, cx, cy, u * (1.15 - i * 0.075), i < 5 ? NAVY : GOLD, i < 5 ? 0.22 : 0.075)),
    glow(d, cx, cy, u * 0.16, LIGHT, 0.35),
    glow(d, cx, cy, u * 0.1, '#ffffff', 0.35),
    text(d, 'subtitle', { y: h * (wide ? 0.14 : tall ? 0.2 : 0.14), font: 'instrument', weight: 700, size: u * 0.036, color: GOLD, upper: true, spacing: 0.34, text: standIns.service, line: 1.2 }),
    text(d, 'title', { x: w * 0.1, w: w * 0.8, y: h * (wide ? 0.22 : tall ? 0.25 : 0.2), font: 'playfair', weight: 700, size: u * (wide ? 0.11 : 0.1), color: LIGHT, text: 'Walking in the Spirit', line: 1.08 }),
    text(d, 'speaker', { y: h * (wide ? 0.55 : tall ? 0.46 : 0.5), font: 'instrument', weight: 600, size: u * 0.04, color: MIST, text: `${standIns.speaker} · ${standIns.whenShort}`, line: 1.2 }),
  ]
  return d
} }

/** One oversized word fills the back, cropped by the edges; the title sits over it. */
const bigword: Template = { key: 'bigword', label: 'Big word', group: 'artistic', blurb: 'A giant word behind the title', make: (w, h) => {
  const { u, wide, story: tall } = shape(w, h), d = doc(w, h, NAVY, 0.55)
  d.layers = [
    shapeLayer(d, 'fade', { w: w * (wide ? 0.85 : 1), h, fill: DARK, dir: wide ? 'left' : 'up', opacity: 0.85, ...(wide ? {} : { y: 0 }) }),
    text(d, 'subtitle', { x: -w * 0.04, y: h * (wide ? 0.02 : tall ? 0.1 : 0.04), w: w * 1.3, align: 'left', font: 'anton', weight: 400, size: u * (wide ? 0.62 : 0.5), color: LIGHT, upper: true, text: 'Faith', line: 0.9, opacity: 0.1, name: 'Big word' }),
    text(d, undefined, { x: w * 0.07, y: h * (wide ? 0.3 : tall ? 0.42 : 0.38), w: w * 0.6, align: 'left', font: 'instrument', weight: 700, size: u * 0.038, color: GOLD, upper: true, spacing: 0.24, text: standIns.service, line: 1.2, name: 'Label' }),
    text(d, 'title', { x: w * 0.07, y: h * (wide ? 0.38 : tall ? 0.46 : 0.45), w: w * (wide ? 0.6 : 0.86), align: 'left', font: 'bricolage', weight: 800, size: u * 0.11, color: '#ffffff', text: 'Faith that moves mountains', line: 1.02 }),
    rule(d, w * 0.07, h * (wide ? 0.78 : tall ? 0.72 : 0.84)),
    text(d, 'speaker', { x: w * 0.07, y: h * (wide ? 0.82 : tall ? 0.75 : 0.87), w: w * 0.6, align: 'left', font: 'instrument', weight: 600, size: u * 0.042, color: MIST, text: `${standIns.speaker} · ${standIns.whenShort}`, line: 1.2 }),
  ]
  return d
} }

export const ARTISTIC: Template[] = [editorial, script, echo, halo, poster, blocks, sunrise, bigword]
