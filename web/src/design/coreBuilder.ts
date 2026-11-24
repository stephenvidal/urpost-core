import { type Doc, type FontKey, type TextLayer, fontString, shapeLayer, textHeight, textLayer, wrap } from './doc'

export type BuilderCopy = { title: string; subtitle: string; part: string; series: string }
export type BuilderStyle = { side: 'left' | 'right'; zoom: number; fx: number; fy: number; titleColor: string; titleFont: FontKey; titleWeight: number }
export const initialStyle: BuilderStyle = { side: 'left', zoom: 1, fx: 0.5, fy: 0.5, titleColor: '#f6ecd6', titleFont: 'bricolage', titleWeight: 800 }

/** Fits using the exact renderer's font and wrap algorithm. Reject instead of clipping. */
function fit(ctx: CanvasRenderingContext2D, l: TextLayer, maxH: number, start: number, min: number) {
  for (let size = start; size >= min; size--) {
    l.size = size
    const lines = wrap(ctx, l)
    ctx.font = fontString(l)
    if (textHeight(lines.length, l) <= maxH && lines.every(line => ctx.measureText(line).width + l.spacing * l.size * Math.max(0, [...line].length - 1) <= l.w)) return l
  }
  throw new Error(`The ${l.name?.replace('core-', '') ?? 'text'} is too long to fit. Shorten it to continue.`)
}

export function makeCoreDoc(ctx: CanvasRenderingContext2D, copy: BuilderCopy, style: BuilderStyle, mediaId: number | null): Doc {
  const d: Doc = { w: 1280, h: 720, bg: { color: '#15264d', media_id: mediaId, dim: .25, zoom: style.zoom, fx: style.fx, fy: style.fy }, layers: [] }
  const x = style.side === 'left' ? 80 : 510, width = 690
  const common = { x, w: width, align: 'left' as const }
  const title = fit(ctx, textLayer(d, { ...common, name: 'core-title', text: copy.title.trim(), font: style.titleFont, size: 104, weight: style.titleWeight, color: style.titleColor, shadow: true, line: 1.03 }), 300, 104, 22)
  const series = copy.series.trim() ? fit(ctx, textLayer(d, { ...common, name: 'core-series', text: copy.series.trim(), font: 'instrument', weight: 700, color: '#e2b45c', line: 1.15 }), 62, 29, 16) : null
  const part = copy.part.trim()
  const footer = [copy.subtitle.trim(), /^\d+[a-z]?$/i.test(part) ? `Part ${part}` : part].filter(Boolean).join('  ·  ')
  const subtitle = footer ? fit(ctx, textLayer(d, { ...common, name: 'core-subtitle', text: footer, font: 'instrument', weight: 600, color: '#f6ecd6', line: 1.15 }), 84, 32, 16) : null
  const titleH = textHeight(wrap(ctx, title).length, title)
  const seriesH = series ? textHeight(wrap(ctx, series).length, series) + 22 : 0
  const subH = subtitle ? 28 + textHeight(wrap(ctx, subtitle).length, subtitle) : 0
  let y = Math.max(75, (720 - titleH - seriesH - subH) / 2)
  if (series) { series.y = y; y += seriesH }
  title.y = y; y += titleH
  if (subtitle) subtitle.y = y + 28
  d.layers = [shapeLayer(d, 'fade', { x: style.side === 'left' ? 0 : 250, y: 0, w: 1030, h: 720, dir: style.side, fill: '#0d1630', opacity: .98 }), ...(series ? [series] : []), title, ...(subtitle ? [subtitle] : [])]
  return d
}

/** Only reusable visual choices travel to a new episode, never its frame or copy. */
export function styleFromDoc(doc: Doc, current: BuilderStyle): BuilderStyle {
  const fade = doc.layers.find(l => l.type === 'shape' && l.shape === 'fade')
  const title = doc.layers.find(l => l.type === 'text' && l.name === 'core-title')
  return { ...current, side: fade?.type === 'shape' && fade.dir === 'right' ? 'right' : 'left', zoom: doc.bg.zoom ?? 1, fx: doc.bg.fx ?? .5, fy: doc.bg.fy ?? .5, titleColor: title?.type === 'text' ? title.color : current.titleColor, titleFont: title?.type === 'text' ? title.font : current.titleFont, titleWeight: title?.type === 'text' ? title.weight : current.titleWeight }
}
