/** Themes: the urPost Hub look is the main one; five presets sit beside it, each with light and dark.
 *  A theme only recolors and reshapes the app (the tokens in styles.css). Thumbnails and posts keep the church's colors.
 *  The choice is kept in this browser, per person's device. */

export type ThemeId = 'hub' | 'navy' | 'ember' | 'crimson' | 'cobalt' | 'forest'
export type Mode = 'auto' | 'light' | 'dark'
type Base = 'warm' | 'cool'

interface Theme { id: ThemeId; name: string; note: string; p: string; pd: string; acc: string; accd: string; font: 'young' | 'brico' | 'fredoka'; r: 'soft' | 'round' | 'sharp'; base: Base; solid: boolean }

export const THEMES: Theme[] = [
  { id: 'hub', name: 'urPost Hub', note: 'Calm teal with serif titles', p: '#0E6B73', pd: '#4FB3BA', acc: '#D18A12', accd: '#E8A93A', font: 'young', r: 'soft', base: 'warm', solid: false },
  { id: 'navy', name: 'Navy and Gold', note: 'Deep navy sidebar, gold accents', p: '#1A2050', pd: '#F0B445', acc: '#C98A12', accd: '#F0B445', font: 'brico', r: 'soft', base: 'cool', solid: true },
  { id: 'ember', name: 'Ember', note: 'Bold and friendly, rounded', p: '#C8431A', pd: '#FF8A5C', acc: '#2346C8', accd: '#8FA2FF', font: 'fredoka', r: 'round', base: 'warm', solid: false },
  { id: 'crimson', name: 'Crimson', note: 'Clean and modern, sharp corners', p: '#A3263A', pd: '#E86A7D', acc: '#B7861B', accd: '#E2B04A', font: 'brico', r: 'sharp', base: 'warm', solid: false },
  { id: 'cobalt', name: 'Cobalt', note: 'Crisp blue with a strong sidebar', p: '#2346C8', pd: '#8C9EFF', acc: '#F0B445', accd: '#F0B445', font: 'brico', r: 'soft', base: 'cool', solid: true },
  { id: 'forest', name: 'Forest', note: 'Quiet green with serif titles', p: '#2E7D4F', pd: '#62C990', acc: '#B7861B', accd: '#E2B04A', font: 'young', r: 'round', base: 'warm', solid: false },
]

const FONT = {
  young: ["'Young Serif', Georgia, serif", '400', '-0.01em'],
  brico: ["'Bricolage Grotesque Variable', 'Avenir Next', system-ui, sans-serif", '700', '-0.02em'],
  fredoka: ["'Fredoka', 'Nunito', system-ui, sans-serif", '600', '0em'],
} as const
const RADIUS = { soft: [8, 12, 18], round: [12, 18, 26], sharp: [3, 5, 8] } as const
const BASE = {
  warm: { light: { bg: '#F5F4F0', surface: '#FFFFFF', surface2: '#EEECE7', line: '#E1DED7', ink: '#18171C', muted: '#6B6862' }, dark: { bg: '#0F0F11', surface: '#18181B', surface2: '#232327', line: '#2D2D32', ink: '#F3F2EE', muted: '#9C9992' } },
  cool: { light: { bg: '#F2F3F8', surface: '#FFFFFF', surface2: '#E9EBF4', line: '#D9DCEA', ink: '#14183A', muted: '#5B6285' }, dark: { bg: '#0C0F21', surface: '#151A36', surface2: '#1D2447', line: '#293060', ink: '#ECEEFB', muted: '#9BA2C8' } },
}
const SEM = {
  light: { ok: '#1E6B45', okS: '#E3F1E8', warn: '#8A5300', warnS: '#FBEFD9', bad: '#B3261E', badS: '#FBE4E1', live: '#C62A1F' },
  dark: { ok: '#6FD39D', okS: '#173A28', warn: '#F2C266', warnS: '#3D2E12', bad: '#FF8479', badS: '#45201D', live: '#FF7B70' },
}

const rgb = (h: string) => [0, 2, 4].map((i) => parseInt(h.replace('#', '').slice(i, i + 2), 16))
const hex = (c: number[]) => '#' + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('')
const mix = (a: string, b: string, t: number) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)) }
const lum = (h: string) => { const [r, g, b] = rgb(h).map((v) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
const contrast = (a: string, b: string) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) }
const readable = (fg: string, bgs: string[], toward: string) => { let c = fg; for (let i = 0; i < 16; i++) { if (bgs.every((b) => contrast(c, b) >= 4.6)) return c; c = mix(c, toward, 0.12) } return c }
const onColor = (c: string) => (contrast('#FFFFFF', c) >= contrast('#141414', c) ? '#FFFFFF' : '#141414')

export function themeVars(t: Theme, mode: 'light' | 'dark'): Record<string, string> {
  const b = BASE[t.base][mode], s = SEM[mode], f = FONT[t.font], r = RADIUS[t.r], dark = mode === 'dark'
  const p = dark ? t.pd : t.p, acc = dark ? t.accd : t.acc
  const pSoft = mix(b.surface, p, dark ? 0.22 : 0.11)
  const pText = readable(p, [pSoft, b.bg, b.surface], dark ? '#FFFFFF' : '#000000')
  const goldSoft = mix(b.surface, acc, dark ? 0.25 : 0.18)
  const chrome = t.solid ? (dark ? mix(t.p, '#000000', 0.55) : t.p) : b.surface
  const hero = dark ? mix(t.p, '#000000', 0.4) : mix(t.p, '#000000', t.solid && t.base === 'cool' ? 0 : 0.14)
  return {
    '--bg': b.bg, '--surface': b.surface, '--surface2': b.surface2, '--surface3': mix(b.surface2, b.ink, 0.06),
    '--line': b.line, '--line-strong': mix(b.line, b.ink, 0.18), '--ink': b.ink, '--ink2': mix(b.ink, b.muted, 0.5), '--ink3': b.muted,
    '--brand': p, '--on-brand': onColor(p), '--brand-soft': pSoft, '--brand-ink': pText,
    '--gold': acc, '--gold-ink': readable(acc, [goldSoft, b.surface], dark ? '#FFFFFF' : '#000000'), '--gold-soft': goldSoft,
    '--ok': s.ok, '--ok-ink': s.ok, '--ok-soft': s.okS, '--warn': s.warn, '--warn-ink': s.warn, '--warn-soft': s.warnS,
    '--bad': s.bad, '--bad-ink': s.bad, '--bad-soft': s.badS, '--live': s.live,
    '--hero-1': hero, '--hero-2': mix(hero, '#FFFFFF', 0.1),
    '--chrome': chrome, '--chrome-ink': t.solid ? '#FFFFFF' : b.ink, '--chrome-dim': t.solid ? 'rgba(255,255,255,.72)' : b.muted,
    '--chrome-hi': t.solid ? 'rgba(255,255,255,.13)' : pSoft, '--chrome-line': t.solid ? 'rgba(255,255,255,.14)' : b.line,
    '--chrome-act': t.solid ? '#FFFFFF' : pText, '--chrome-mark': t.solid ? acc : p,
    '--display': f[0], '--dw': f[1], '--dt': f[2], '--r-s': `${r[0]}px`, '--r-m': `${r[1]}px`, '--r-l': `${r[2]}px`,
    '--scrim': dark ? 'rgba(2,5,14,.66)' : 'rgba(10,16,34,.5)',
    '--shadow-1': dark ? '0 1px 2px rgba(0,0,0,.5)' : '0 1px 2px rgba(24,23,28,.05), 0 2px 8px rgba(24,23,28,.04)',
    '--shadow-2': dark ? '0 18px 50px rgba(0,0,0,.55)' : '0 2px 4px rgba(24,23,28,.06), 0 14px 40px rgba(24,23,28,.14)',
  }
}

export interface Choice { id: ThemeId; mode: Mode }
const KEY = 'urpost-theme'

export function loadChoice(): Choice {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || 'null')
    if (v && THEMES.some((t) => t.id === v.id)) return { id: v.id, mode: ['auto', 'light', 'dark'].includes(v.mode) ? v.mode : 'auto' }
  } catch { /* storage may be unavailable */ }
  return { id: 'hub', mode: 'auto' }
}

export const resolveMode = (m: Mode): 'light' | 'dark' =>
  m !== 'auto' ? m : window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'

/** Paints the theme on the page. `data-theme` always names the mode so the base stylesheet agrees with the tokens. */
export function applyTheme(c: Choice): void {
  const theme = THEMES.find((t) => t.id === c.id) ?? THEMES[0]
  const mode = resolveMode(c.mode)
  const root = document.documentElement
  root.setAttribute('data-theme', mode)
  root.setAttribute('data-preset', theme.id)
  for (const [k, v] of Object.entries(themeVars(theme, mode))) root.style.setProperty(k, v)
  root.style.colorScheme = mode
  try { localStorage.setItem(KEY, JSON.stringify(c)) } catch { /* optional */ }
}
