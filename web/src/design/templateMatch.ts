import type { TemplateRow } from '../api'
import type { Doc } from './doc'

// The browser's copy of the server's look-alike rule (api/studio.py `look_alike`), so the "Save as a new
// template" step can say which saved template this one looks like before anything is saved.

const TAIL = /(\s*(\(\d+\)|copy|\d+|v\d+|#\d+|-|–))+$/i

export const baseName = (name: string) => name.toLocaleLowerCase().split(/\s+/).filter(Boolean).join(' ').replace(TAIL, '').trim()

const skeleton = (d: Doc) => d.layers.map((l) => `${l.type}|${l.type === 'shape' ? l.shape : ''}|${'slot' in l && l.slot ? l.slot : ''}`)

export function looksLike(name: string, doc: Doc, t: TemplateRow): boolean {
  if (t.width !== doc.w || t.height !== doc.h) return false
  if (baseName(name) && baseName(name) === baseName(t.name)) return true
  const a = skeleton(doc), b = skeleton(t.doc)
  if (!a.length || !b.length) return false
  let same = 0
  for (let i = 0; i < Math.min(a.length, b.length); i++) if (a[i] === b[i]) same++
  return same / Math.max(a.length, b.length) >= 0.8
}

export const sameName = (a: string, b: string) => a.trim().toLocaleLowerCase() === b.trim().toLocaleLowerCase()
