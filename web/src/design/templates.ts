import { shapeLayer, textLayer, type Doc, type ShapeLayer, type Slot, type TextLayer } from './doc'

/** The built-in starting points. Every one is laid out for the four sizes (wide, square, portrait, story), uses only the
 *  palette and fonts the brand kit swaps (navy #15264d, dark #0d1630, gold #e2b45c, light #f6ecd6; heading = Bricolage,
 *  body = Instrument Sans), and tags its words as slots so a service can fill them in. */
export type Template = { key: string; label: string; blurb: string; /** false: the page is a colour, auto-design keeps the photo out of it */ photo?: boolean; make: (w: number, h: number) => Doc }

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
    text(d, 'subtitle', { x: pad, y: h * 0.17, w: w * 0.52, align: 'left', font: 'instrument', weight: 700, size: u * 0.042, color: GOLD, upper: true, spacing: 0.22, text: 'Sunday service', line: 1.2 }),
    text(d, 'title', { x: pad, y: h * 0.25, w: w * 0.54, align: 'left', font: 'bricolage', weight: 800, size: u * 0.118, color: LIGHT, text: 'Walking in the Spirit', line: 1.02 }),
    rule(d, pad, h * 0.69),
    text(d, 'speaker', { x: pad, y: h * 0.74, w: w * 0.5, align: 'left', font: 'instrument', weight: 600, size: u * 0.052, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
    text(d, 'date', { x: pad, y: h * 0.82, w: w * 0.5, align: 'left', font: 'instrument', weight: 400, size: u * 0.038, color: GOLD, text: 'Nov 30 · 11 AM', line: 1.2 }),
  ] : [
    shapeLayer(d, 'fade', { x: 0, y: h * (tall ? 0.38 : 0.32), w, h: h * (tall ? 0.62 : 0.68), fill: DARK, dir: 'down', opacity: 0.97 }),
    text(d, 'subtitle', { x: pad, y: h * (tall ? 0.6 : 0.5), w: w - pad * 2, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.22, text: 'Sunday service', line: 1.2 }),
    text(d, 'title', { x: pad, y: h * (tall ? 0.65 : 0.56), w: w - pad * 2, align: 'left', font: 'bricolage', weight: 800, size: u * 0.105, color: LIGHT, text: 'Walking in the Spirit', line: 1.02 }),
    rule(d, pad, h * (tall ? 0.855 : 0.81)),
    text(d, 'speaker', { x: pad, y: h * (tall ? 0.88 : 0.86), w: w * 0.55, align: 'left', font: 'instrument', weight: 600, size: u * 0.045, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
    text(d, 'date', { x: w * 0.5, y: h * (tall ? 0.88 : 0.86), w: w * 0.42, align: 'right', font: 'instrument', weight: 400, size: u * 0.04, color: GOLD, text: 'Nov 30 · 11 AM', line: 1.2 }),
  ]
  return d
} }

/** Everything centred over a dimmed picture. Calm, works with any photo. */
const centered: Template = { key: 'centered', label: 'Centred title', blurb: 'Title over a dimmed photo', make: (w, h) => {
  const { u, tall } = shape(w, h), d = doc(w, h, NAVY, 0.42)
  d.layers = [
    glow(d, w / 2, h * 0.5, u * 0.4, GOLD, 0.05),
    text(d, 'subtitle', { y: h * (tall ? 0.34 : 0.24), size: u * 0.042, font: 'instrument', weight: 700, color: GOLD, upper: true, spacing: 0.3, text: 'Sunday service', line: 1.2 }),
    text(d, 'title', { x: w * 0.08, w: w * 0.84, y: h * (tall ? 0.39 : 0.32), size: u * (tall ? 0.115 : 0.125), font: 'bricolage', weight: 800, color: LIGHT, shadow: true, text: 'Walking in the Spirit', line: 1.02 }),
    rule(d, w / 2 - w * 0.045, h * (tall ? 0.63 : 0.7)),
    text(d, 'speaker', { y: h * (tall ? 0.66 : 0.75), size: u * 0.048, font: 'instrument', weight: 600, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
    text(d, 'date', { y: h * (tall ? 0.71 : 0.83), size: u * 0.036, font: 'instrument', weight: 400, color: GOLD, upper: true, spacing: 0.18, text: 'Nov 30 · 11 AM', line: 1.2 }),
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
    text(d, 'subtitle', { x: pad, y: h * 0.07, w: w - pad * 2, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.3, text: 'New series', line: 1.2 }),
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
    text(d, 'speaker', { x: pad, y: h * (wide ? 0.8 : tall ? 0.74 : 0.79), w: w * 0.6, align: 'left', font: 'instrument', weight: 700, size: u * 0.042, color: GOLD, upper: true, spacing: 0.18, text: 'Bishop Curtis', line: 1.2 }),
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
    text(d, 'date', { x: w * 0.07, y: h * (wide ? 0.82 : tall ? 0.78 : 0.82), w: w * 0.7, align: 'left', font: 'oswald', weight: 600, size: u * 0.06, color: GOLD, upper: true, spacing: 0.1, text: 'Today · 11 AM', line: 1.2 }),
    text(d, 'speaker', { x: w * 0.07, y: h * (wide ? 0.9 : tall ? 0.83 : 0.9), w: w * 0.7, align: 'left', font: 'instrument', weight: 600, size: u * 0.04, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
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
      text(d, 'subtitle', { x: w * 0.06, y: h * 0.2, w: w * 0.38, align: 'left', font: 'instrument', weight: 700, size: u * 0.04, color: GOLD, upper: true, spacing: 0.22, text: 'Sunday service', line: 1.2 }),
      text(d, 'title', { x: w * 0.06, y: h * 0.28, w: w * 0.4, align: 'left', font: 'bricolage', weight: 800, size: u * 0.104, color: LIGHT, text: 'Walking in the Spirit', line: 1.04 }),
      text(d, 'speaker', { x: w * 0.06, y: h * 0.76, w: w * 0.4, align: 'left', font: 'instrument', weight: 600, size: u * 0.05, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
      text(d, 'date', { x: w * 0.06, y: h * 0.84, w: w * 0.4, align: 'left', font: 'instrument', weight: 400, size: u * 0.036, color: GOLD, text: 'Nov 30 · 11 AM', line: 1.2 }),
    ]
  } else {
    const ph = h * (tall ? 0.52 : 0.55)
    d.layers = [
      shapeLayer(d, 'rect', { x: 0, y: ph, w, h: h - ph, fill: NAVY, radius: 0 }),
      shapeLayer(d, 'rect', { x: 0, y: ph - 6, w, h: 12, fill: GOLD, radius: 0 }),
      text(d, 'subtitle', { x: w * 0.08, y: ph + h * 0.04, w: w * 0.84, align: 'left', font: 'instrument', weight: 700, size: u * 0.036, color: GOLD, upper: true, spacing: 0.22, text: 'Sunday service', line: 1.2 }),
      text(d, 'title', { x: w * 0.08, y: ph + h * 0.085, w: w * 0.84, align: 'left', font: 'bricolage', weight: 800, size: u * 0.085, color: LIGHT, text: 'Walking in the Spirit', line: 1.04 }),
      text(d, 'speaker', { x: w * 0.08, y: h * (tall ? 0.9 : 0.9), w: w * 0.5, align: 'left', font: 'instrument', weight: 600, size: u * 0.04, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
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
    text(d, 'subtitle', { x: pad * 2, y: y0 + sh * 0.1, w: w - pad * 4, align: 'left', font: 'instrument', weight: 700, size: u * 0.032, color: GOLD, upper: true, spacing: 0.2, text: 'Sunday service · Nov 30', line: 1.2 }),
    text(d, 'title', { x: pad * 2, y: y0 + sh * 0.3, w: w - pad * 4, align: 'left', font: 'bricolage', weight: 800, size: u * (wide ? 0.07 : 0.062), color: LIGHT, text: 'Walking in the Spirit', line: 1.04 }),
    text(d, 'speaker', { x: pad * 2, y: y0 + sh * 0.72, w: w - pad * 4, align: 'left', font: 'instrument', weight: 600, size: u * 0.037, color: MIST, text: 'Bishop Curtis', line: 1.2 }),
  ]
  return d
} }

export const TEMPLATES: Template[] = [blank, hero, centered, series, quote, live, split, verse, invite, lower]

