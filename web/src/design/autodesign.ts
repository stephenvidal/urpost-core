import { fillSlots, fontString, loadFonts, textHeight, withKit, wrap, type Doc, type Kit, type Layer, type TextLayer } from './doc'
import { ARTISTIC, TEMPLATES, type Template } from './templates'

/** What a service gives a thumbnail. Empty words hide their layer instead of leaving the template's sample text. */
export type ServiceWords = { title: string; series?: string; speaker?: string; date?: string; subtitle?: string }

const ALL = [...TEMPLATES, ...ARTISTIC]
const byKey = (k: string) => ALL.find((t) => t.key === k)!
/** Layouts that suit any sermon. Purpose-made ones (quote, scripture, invitation, live) stay in the gallery. */
const WITH_PHOTO = ['hero', 'halo', 'poster', 'split', 'editorial', 'blocks', 'echo', 'lower', 'centered', 'bigword']
const WITH_SERIES = ['hero', 'halo', 'poster', 'series', 'blocks', 'editorial', 'split', 'echo', 'lower', 'centered']
const NO_PHOTO = ['sunrise', 'script', 'echo', 'centered', 'bigword', 'series']

/** The order auto-design walks through. "Show three more" moves along it. */
export function lineup(w: ServiceWords, photo: boolean): Template[] {
  const keys = !photo ? NO_PHOTO : w.series?.trim() ? WITH_SERIES : WITH_PHOTO
  return keys.map(byKey)
}

let scratch: CanvasRenderingContext2D | null = null
const ctx = () => (scratch ??= document.createElement('canvas').getContext('2d')!)

const MAX_LINES: Record<string, number> = { title: 3, subtitle: 2, speaker: 1, date: 1 }

/** Shrinks each filled-in text until it keeps to its lines and stops before the next thing below it.
 *  Never below 45% of the template's size, so a very long title wraps instead of becoming unreadable. */
export function fitWords(d: Doc): Doc {
  const c = ctx()
  const layers = d.layers.map((l) => ({ ...l })) as Layer[]
  const obstacles = layers.filter((l) => !l.hidden && l.name !== 'Echo' && (l.type === 'text' || (l.type === 'shape' && l.h < d.h * 0.12) || l.type === 'image'))
  for (const l of layers) {
    if (l.type !== 'text' || l.hidden || !l.slot || l.name === 'Echo') continue
    const below = obstacles.filter((o) => o !== l && o.y > l.y + 1 && o.x < l.x + l.w && o.x + (o.type === 'text' ? o.w : o.w) > l.x)
      .map((o) => o.y)
    const room = Math.min(d.h - Math.min(d.w, d.h) * 0.04, ...below) - l.y - l.size * 0.15
    const start = l.size, floor = start * 0.45, max = MAX_LINES[l.slot] ?? 2
    for (let size = start; size >= floor; size -= Math.max(1, start * 0.04)) {
      l.size = size
      const lines = wrap(c, l)
      c.font = fontString(l)
      const widest = Math.max(...lines.map((s) => c.measureText(s).width + l.spacing * l.size * Math.max(0, [...s].length - 1)))
      if (lines.length <= max && textHeight(lines.length, l) <= room && widest <= l.w + 1) break
    }
  }
  // Echo: the outlined copies take the fitted title's size and stack straight above it.
  const title = layers.find((l): l is TextLayer => l.type === 'text' && l.slot === 'title' && l.name === 'Title')
  const echoes = layers.filter((l): l is TextLayer => l.type === 'text' && l.name === 'Echo').sort((a, b) => b.y - a.y)
  if (title && echoes.length) {
    const step = textHeight(wrap(c, title).length, title) * 0.98
    echoes.forEach((e, i) => { e.size = title.size; e.y = title.y - step * (i + 1) })
  }
  return { ...d, layers }
}

/** Puts a service's words and picture into any layout with slots: a template or a design used before.
 *  A slot the service has nothing for is hidden, never left showing old or sample words. */
export function refill(d: Doc, words: ServiceWords, photo: number | null, keepPicture = false): Doc {
  const values = { title: words.title.trim(), subtitle: (words.series || words.subtitle || '').trim(), speaker: (words.speaker ?? '').trim(), date: (words.date ?? '').trim(), photo }
  let out = fillSlots(d, values)
  out = { ...out, layers: out.layers.map((l) => (l.type === 'text' && l.slot && l.slot !== 'title' && !values[l.slot as 'subtitle' | 'speaker' | 'date'] ? { ...l, hidden: true } : l.type === 'text' && l.slot ? { ...l, hidden: false } : l)) }
  if (photo === null && !keepPicture) out = { ...out, bg: { ...out.bg, media_id: null } }
  return fitWords(out)
}

/** One finished candidate: the template filled with the service's words and picture, in the church's kit. */
export function candidate(t: Template, w: number, h: number, words: ServiceWords, kit: Kit | null, photo: number | null): Doc {
  return refill(withKit(t.make(w, h), kit), words, photo)
}

/** A design used before, ready for this week: same look, this week's words, and this week's picture when one is chosen. */
export function reuse(d: Doc, words: ServiceWords, photo: number | null): Doc {
  const sized = { ...d, layers: d.layers.map((l) => l) }
  return refill(sized, words, photo, true)
}

/** True when a saved layout has words that fill in from a service, so it can be reused week to week. */
export const hasSlots = (d: Doc) => d.layers.some((l) => l.type === 'text' && l.slot === 'title')

/** Three candidates, starting at `page` (0, 1, 2…) along the lineup; fonts are loaded first so fitting measures true widths. */
export async function threeLooks(words: ServiceWords, kit: Kit | null, photo: number | null, page = 0, w = 1280, h = 720): Promise<{ key: string; label: string; doc: Doc }[]> {
  const list = lineup(words, photo !== null)
  const picks = [0, 1, 2].map((i) => list[(page * 3 + i) % list.length])
  await Promise.all(picks.map((t) => loadFonts(withKit(t.make(w, h), kit))))
  return picks.map((t) => ({ key: t.key, label: t.label, doc: candidate(t, w, h, words, kit, photo) }))
}

export type { TextLayer }
