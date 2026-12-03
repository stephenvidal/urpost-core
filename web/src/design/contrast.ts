import { box, render, type Doc, type Images, type TextLayer } from './doc'

/** Readable text: checks each visible text layer against what is drawn under it (background, picture, boxes below it)
 *  and says which ones are hard to read, with a colour that would read better. It only looks at the design, the same
 *  drawing the editor and the saved picture use, so a fix is exactly what will be saved. */

const lum = (r: number, g: number, b: number) => {
  const f = (v: number) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
  return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)
}
const ratio = (a: number, b: number) => (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
export function hexLum(hex: string): number {
  const n = parseInt(hex.replace('#', '').padEnd(6, '0').slice(0, 6), 16)
  return lum((n >> 16) & 255, (n >> 8) & 255, n & 255)
}

export type Hard = { id: string; ratio: number; color: string; shadow: boolean }
const LIGHT = '#ffffff', DARK = '#111111'
const ENOUGH = 3  // big display text: WCAG's large-text level

/** The text layers that are hard to read, and what would fix each one. Text with an outline is left alone. */
export function hardToRead(d: Doc, images: Images, scale = 0.125): Hard[] {
  const c = document.createElement('canvas')
  c.width = Math.max(1, Math.round(d.w * scale))
  c.height = Math.max(1, Math.round(d.h * scale))
  const ctx = c.getContext('2d', { willReadFrequently: true })
  if (!ctx) return []
  const out: Hard[] = []
  d.layers.forEach((l, i) => {
    if (l.type !== 'text' || l.hidden || !l.text.trim() || l.outline > 0) return
    const under: Doc = { ...d, layers: d.layers.slice(0, i).filter((x) => x.type !== 'text') }
    ctx.setTransform(scale, 0, 0, scale, 0, 0)
    try { render(ctx, under, images) } catch { return }
    const b = box(l)
    const x = Math.max(0, Math.floor(b.x * scale)), y = Math.max(0, Math.floor(b.y * scale))
    const w = Math.min(c.width - x, Math.ceil(b.w * scale)), h = Math.min(c.height - y, Math.ceil(b.h * scale))
    if (w <= 0 || h <= 0) return
    let px: Uint8ClampedArray
    try { px = ctx.getImageData(x, y, w, h).data } catch { return }  // a picture from elsewhere can't be read
    const ls: number[] = []
    for (let k = 0; k < px.length; k += 4) ls.push(lum(px[k], px[k + 1], px[k + 2]))
    if (!ls.length) return
    ls.sort((a, b2) => a - b2)
    const lo = ls[Math.floor(ls.length * 0.2)], hi = ls[Math.floor(ls.length * 0.8)]
    const worst = (fg: number) => Math.min(ratio(fg, lo), ratio(fg, hi))
    const now = worst(hexLum(l.color)) * (l.shadow ? 1.25 : 1)
    if (now >= ENOUGH) return
    const light = worst(hexLum(LIGHT)), dark = worst(hexLum(DARK))
    const color = light >= dark ? LIGHT : DARK
    out.push({ id: l.id, ratio: Math.round(now * 10) / 10, color, shadow: Math.max(light, dark) < ENOUGH })
  })
  return out
}

/** The design with each hard-to-read text in its better colour (and a shadow where no plain colour is enough). */
export function makeReadable(d: Doc, hard: Hard[]): Doc {
  if (!hard.length) return d
  const by = new Map(hard.map((h) => [h.id, h]))
  return { ...d, layers: d.layers.map((l) => {
    const h = by.get(l.id)
    return h && l.type === 'text' ? ({ ...l, color: h.color, shadow: l.shadow || h.shadow } as TextLayer) : l
  }) }
}
