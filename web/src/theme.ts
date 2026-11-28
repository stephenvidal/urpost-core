/** Look and feel, from the urPost style guide (docs/BLUEPRINT is older; the guide wins: project file design/urpost-style-guide.md).
 *  Two levels. The organization sets the brand colour, the two fonts, the app name and logo; they come with /api/auth/me,
 *  so everyone sees them on their next load. A person sets only mode, text size and motion. Thumbnails and posts keep their
 *  own brand kit colours. Every colour token is derived here, in one place, so the contrast floor holds for any colour. */

export type Mode = 'auto' | 'light' | 'dark'
export type ColourId = 'year' | 'advent' | 'feast' | 'ordinary' | 'pentecost' | 'custom'
export type SeasonId = 'advent' | 'feast' | 'ordinary' | 'pentecost'
export type DisplayFont = 'bodoni' | 'playfair' | 'young' | 'fraunces' | 'bricolage' | 'montserrat'
export type BodyFont = 'hanken' | 'instrument' | 'inter' | 'source' | 'atkinson' | 'nunito'
export type TextSize = 90 | 100 | 112 | 125 | 140
export type Motion = 'auto' | 'reduce' | 'full'

/** What an organization chooses (api/appearance.py). */
/** A Google font core downloaded for this church and serves itself (api/appearance.py). */
export interface GoogleFont { family: string; category: string; files: { weight: number; style: 'normal' | 'italic'; url: string }[]; title_weight: number; title_italic: boolean }
/** A font choice is one of the bundled keys, or `g:<id>` for a Google font. */
export interface OrgLook { colour: ColourId; custom: string; display_font: DisplayFont | string; body_font: BodyFont | string; app_name: string; logo_media_id: number | null; saved: boolean; google?: Record<string, GoogleFont> }
/** What a person chooses. */
export interface Prefs { mode: Mode; text_size: TextSize; motion: Motion }
export interface Look { org: OrgLook; prefs: Prefs }

export const DEFAULT_ORG: OrgLook = { colour: 'year', custom: '#4B44C2', display_font: 'bodoni', body_font: 'hanken', app_name: '', logo_media_id: null, saved: false }
export const DEFAULT_PREFS: Prefs = { mode: 'auto', text_size: 100, motion: 'auto' }
export const TEXT_SIZES: TextSize[] = [90, 100, 112, 125, 140]

// ---- Season presets (guide 2.1) ------------------------------------------------------------------------------------
export const SEASONS: Record<SeasonId, { name: string; when: string; light: string; dark: string; deep: string }> = {
  advent: { name: 'Advent violet', when: 'Advent and Lent', light: '#4B44C2', dark: '#B0AAFF', deep: '#2A2570' },
  feast: { name: 'Feast gold', when: 'Christmas and Easter', light: '#8A5A00', dark: '#EDBE57', deep: '#3A2805' },
  ordinary: { name: 'Ordinary green', when: 'Ordinary Time', light: '#2A6E4D', dark: '#86D3A6', deep: '#14382A' },
  pentecost: { name: 'Pentecost red', when: 'Pentecost', light: '#B03221', dark: '#FF927C', deep: '#4E1610' },
}

// ---- Fonts (guide 3 and 6.1): bundled with fontsource, so no third-party font requests -----------------------------
interface DisplaySpec { name: string; css: string; weight: string; track: string; italic: boolean }
export const DISPLAY_FONTS: Record<DisplayFont, DisplaySpec> = {
  bodoni: { name: 'Bodoni Moda', css: "'Bodoni Moda Variable', 'Didot', Georgia, serif", weight: '600', track: '-0.025em', italic: true },
  playfair: { name: 'Playfair Display', css: "'Playfair Display Variable', Georgia, serif", weight: '600', track: '-0.02em', italic: true },
  young: { name: 'Young Serif', css: "'Young Serif', Georgia, serif", weight: '400', track: '-0.01em', italic: false },
  fraunces: { name: 'Fraunces', css: "'Fraunces Variable', Georgia, serif", weight: '600', track: '-0.02em', italic: true },
  bricolage: { name: 'Bricolage Grotesque', css: "'Bricolage Grotesque Variable', 'Avenir Next', system-ui, sans-serif", weight: '700', track: '-0.025em', italic: false },
  montserrat: { name: 'Montserrat', css: "'Montserrat Variable', 'Avenir Next', system-ui, sans-serif", weight: '700', track: '-0.025em', italic: false },
}
export const BODY_FONTS: Record<BodyFont, { name: string; css: string }> = {
  hanken: { name: 'Hanken Grotesk', css: "'Hanken Grotesk Variable', system-ui, -apple-system, 'Segoe UI', sans-serif" },
  instrument: { name: 'Instrument Sans', css: "'Instrument Sans Variable', system-ui, -apple-system, 'Segoe UI', sans-serif" },
  inter: { name: 'Inter', css: "'Inter Variable', system-ui, -apple-system, 'Segoe UI', sans-serif" },
  source: { name: 'Source Sans 3', css: "'Source Sans 3 Variable', system-ui, -apple-system, 'Segoe UI', sans-serif" },
  atkinson: { name: 'Atkinson Hyperlegible', css: "'Atkinson Hyperlegible', system-ui, -apple-system, 'Segoe UI', sans-serif" },
  nunito: { name: 'Nunito Sans', css: "'Nunito Sans Variable', system-ui, -apple-system, 'Segoe UI', sans-serif" },
}

// ---- Colour maths ---------------------------------------------------------------------------------------------------
const rgb = (h: string) => [0, 2, 4].map((i) => parseInt(h.replace('#', '').slice(i, i + 2), 16))
const hex = (c: number[]) => '#' + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('')
export const mix = (a: string, b: string, t: number) => { const x = rgb(a), y = rgb(b); return hex(x.map((v, i) => v + (y[i] - v) * t)) }
const lin = (v: number) => { const s = v / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4 }
export const lum = (h: string) => { const [r, g, b] = rgb(h).map(lin); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
export const contrast = (a: string, b: string) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) }
/** Moves `fg` toward `toward` until it reads at 4.6:1 on every background (a little over 4.5 so rounding never fails). */
export const readable = (fg: string, bgs: string[], toward: string) => { let c = fg; for (let i = 0; i < 24; i++) { if (bgs.every((b) => contrast(c, b) >= 4.6)) return c; c = mix(c, toward, 0.1) } return c }
const INK_ON = '#14121C'
const onColor = (c: string) => (contrast('#FFFFFF', c) >= contrast(INK_ON, c) ? '#FFFFFF' : INK_ON)

function toHsl(h: string): [number, number, number] {
  const [r, g, b] = rgb(h).map((v) => v / 255)
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2, d = mx - mn
  if (!d) return [0, 0, l]
  const s = d / (1 - Math.abs(2 * l - 1))
  const hue = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4
  return [(hue * 60 + 360) % 360, s, l]
}
function fromHsl(h: number, s: number, l: number): string {
  const c = (1 - Math.abs(2 * l - 1)) * s, x = c * (1 - Math.abs(((h / 60) % 2) - 1)), m = l - c / 2
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x]
  return hex([(r + m) * 255, (g + m) * 255, (b + m) * 255])
}

// CIE Lab distance, used only to warn when a custom colour is too close to the live red.
function lab(h: string): [number, number, number] {
  const [r, g, b] = rgb(h).map(lin)
  const x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047, y = 0.2126 * r + 0.7152 * g + 0.0722 * b, z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883
  const f = (t: number) => (t > 0.008856 ? Math.cbrt(t) : 7.787 * t + 16 / 116)
  return [116 * f(y) - 16, 500 * (f(x) - f(y)), 200 * (f(y) - f(z))]
}
export const deltaE = (a: string, b: string) => { const x = lab(a), y = lab(b); return Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]) }
export const LIVE_RED = '#D42F22'
export const nearLive = (c: string) => deltaE(c, LIVE_RED) < 12
/** The closest colour (same lightness and strength, turned the fewest degrees) that is not mistaken for live red. */
export function nearestSafe(c: string): string {
  const [h, s, l] = toHsl(c)
  for (let d = 4; d <= 180; d += 4) for (const sign of [1, -1]) { const t = fromHsl((h + sign * d + 360) % 360, s, l); if (!nearLive(t)) return t }
  return c
}

// ---- Church year (guide 2.1): computed in code from the date, never a network call ------------------------------------
const day = (y: number, m: number, d: number) => Date.UTC(y, m - 1, d)
/** Easter Sunday, anonymous Gregorian algorithm, as a UTC day number. */
export function easter(y: number): number {
  const a = y % 19, b = Math.floor(y / 100), c = y % 100, d = Math.floor(b / 4), e = b % 4, f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3)
  const h = (19 * a + b - d - g + 15) % 30, i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451)
  const month = Math.floor((h + l - 7 * m + 114) / 31), dd = ((h + l - 7 * m + 114) % 31) + 1
  return day(y, month, dd)
}
const DAY_MS = 86_400_000
/** The preset for a calendar date (y, m, d). */
export function seasonOn(y: number, m: number, d: number): SeasonId {
  const t = day(y, m, d), e = easter(y)
  const dec24 = day(y, 12, 24), advent = dec24 - new Date(dec24).getUTCDay() * DAY_MS - 21 * DAY_MS  // the 4th Sunday before 25 Dec
  if (t >= advent && t <= dec24) return 'advent'
  if (t >= day(y, 12, 25) || t <= day(y, 1, 6)) return 'feast'  // Christmas to Epiphany
  if (t >= e - 46 * DAY_MS && t <= e - DAY_MS) return 'advent'  // Lent: Ash Wednesday to Holy Saturday
  if (t >= e && t < e + 49 * DAY_MS) return 'feast'  // Easter to the eve of Pentecost
  if (t === e + 49 * DAY_MS) return 'pentecost'
  return 'ordinary'
}
export function seasonToday(tz: string, now = new Date()): SeasonId {
  try {
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: tz, year: 'numeric', month: 'numeric', day: 'numeric' }).formatToParts(now).map((x) => [x.type, +x.value]))
    return seasonOn(p.year, p.month, p.day)
  } catch { return seasonOn(now.getFullYear(), now.getMonth() + 1, now.getDate()) }
}

// ---- Tokens ---------------------------------------------------------------------------------------------------------
const NEUTRAL = {
  light: { bg: '#F4F4F0', surface: '#FFFFFF', surface2: '#E9E9E3', line: '#E0DFD8', ink: '#1C1B22', ink2: '#55535E', ink3: '#8A8893' },
  dark: { bg: '#15141B', surface: '#1D1C25', surface2: '#26252F', line: '#2D2C37', ink: '#EEEDF3', ink2: '#B4B2BF', ink3: '#7F7D8B' },
}
const SEM = {
  light: { live: '#D42F22', ok: '#1E7A53', warn: '#A25B00', warnS: '#FBEFD9', okS: '#E1F1E8', badS: '#FBE4E1' },
  dark: { live: '#FF5D4F', ok: '#5BC99B', warn: '#F2A647', warnS: '#3A2A12', okS: '#14321F', badS: '#45201D' },
}

export interface Brand { light: string; dark: string; deep: string }
/** From one custom colour: the dark-mode value (lightness raised until 4.6:1 on the dark surface) and the deep hero value (about 20% lightness). */
export function deriveBrand(custom: string): Brand {
  const [h, s, l] = toHsl(custom)
  let dark = custom
  for (let L = Math.max(l, 0.5); L <= 0.92; L += 0.02) { dark = fromHsl(h, s, L); if (contrast(dark, NEUTRAL.dark.surface) >= 4.6 && contrast(dark, NEUTRAL.dark.bg) >= 4.6) break }
  return { light: custom, dark, deep: fromHsl(h, Math.min(s, 0.7), 0.2) }
}
export function brandFor(org: OrgLook, tz: string, now = new Date()): Brand {
  if (org.colour === 'custom') return deriveBrand(org.custom)
  const id = org.colour === 'year' ? seasonToday(tz, now) : org.colour
  const s = SEASONS[id]
  return { light: s.light, dark: s.dark, deep: s.deep }
}

/** A button fill that reads under its label at 4.5:1, plus that label colour. The raw colour stays for tallies and rings. */
export function fillFor(c: string): { fill: string; on: string } {
  let fill = c, on = onColor(fill)
  const toward = on === '#FFFFFF' ? '#000000' : '#FFFFFF'
  for (let i = 0; i < 24 && contrast(on, fill) < 4.5; i++) fill = mix(fill, toward, 0.06), on = onColor(fill)
  if (contrast(on, fill) < 4.5) { fill = c; on = INK_ON; for (let i = 0; i < 24 && contrast(on, fill) < 4.5; i++) fill = mix(fill, '#FFFFFF', 0.06) }
  return { fill, on }
}

const generic = (cat: string) => (cat === 'serif' ? 'Georgia, serif' : cat === 'monospace' ? 'ui-monospace, monospace' : cat === 'handwriting' || cat === 'display' ? 'Georgia, serif' : "system-ui, -apple-system, 'Segoe UI', sans-serif")
/** The font stack for a choice; a Google font falls back to a generic family so the page never waits on it. */
export function displaySpec(id: string, google?: Record<string, GoogleFont>): DisplaySpec {
  if (id in DISPLAY_FONTS) return DISPLAY_FONTS[id as DisplayFont]
  const g = google?.[id.slice(2)]
  if (!g) return DISPLAY_FONTS.bodoni
  return { name: g.family, css: `'${g.family}', ${generic(g.category)}`, weight: String(g.title_weight), track: '-0.02em', italic: g.title_italic }
}
export function bodyCss(id: string, google?: Record<string, GoogleFont>): string {
  if (id in BODY_FONTS) return BODY_FONTS[id as BodyFont].css
  const g = google?.[id.slice(2)]
  return g ? `'${g.family}', ${generic(g.category)}` : BODY_FONTS.hanken.css
}
/** Makes the browser's @font-face rules for the church's downloaded Google fonts (from core, never a third party). */
export function loadGoogleFaces(google?: Record<string, GoogleFont>): void {
  let el = document.getElementById('urpost-gfonts') as HTMLStyleElement | null
  if (!el) { el = document.createElement('style'); el.id = 'urpost-gfonts'; document.head.appendChild(el) }
  el.textContent = Object.values(google ?? {}).flatMap((g) => g.files.map((f) => `@font-face{font-family:'${g.family}';font-style:${f.style};font-weight:${f.weight};font-display:swap;src:url(${f.url}) format('woff2')}`)).join('\n')
}

export function themeVars(brand: Brand, mode: 'light' | 'dark', fonts: { display: string; body: string; google?: Record<string, GoogleFont> }): Record<string, string> {
  const n = NEUTRAL[mode], s = SEM[mode], dark = mode === 'dark'
  const raw = dark ? brand.dark : brand.light
  const { fill, on } = fillFor(raw)
  const soft = mix(n.surface, raw, dark ? 0.18 : 0.09)
  const ink = readable(raw, [n.bg, n.surface, soft], dark ? '#FFFFFF' : '#000000')
  const ink3 = readable(n.ink3, [n.bg, n.surface, n.surface2], n.ink)  // the guide's ink3 is a little under 4.5:1 on paper; nudged to pass
  const warnInk = readable(s.warn, [s.warnS, n.surface, n.bg], dark ? '#FFFFFF' : '#000000')
  const okInk = readable(s.ok, [s.okS, n.surface, n.bg], dark ? '#FFFFFF' : '#000000')
  const badInk = readable(s.live, [s.badS, n.surface, n.bg], dark ? '#FFFFFF' : '#000000')
  const d = displaySpec(fonts.display, fonts.google)
  return {
    '--bg': n.bg, '--surface': n.surface, '--surface2': n.surface2, '--surface3': mix(n.surface2, n.ink, 0.06),
    '--line': n.line, '--line-strong': mix(n.line, n.ink, 0.18), '--ink': n.ink, '--ink2': n.ink2, '--ink3': ink3,
    '--brand': fill, '--brand-raw': raw, '--on-brand': on, '--brand-soft': soft, '--brand-ink': ink,
    // The old "gold" names now only mean "a person should look / next": the warning amber, never a second brand accent.
    '--gold': s.warn, '--gold-ink': warnInk, '--gold-soft': s.warnS,
    '--ok': s.ok, '--ok-ink': okInk, '--ok-soft': s.okS, '--warn': s.warn, '--warn-ink': warnInk, '--warn-soft': s.warnS,
    '--bad': s.live, '--bad-ink': badInk, '--bad-soft': s.badS, '--live': s.live,
    '--hero-1': brand.deep, '--hero-2': mix(brand.deep, '#FFFFFF', 0.1), '--hero-glow': `${brand.dark}66`,
    '--chrome': n.bg, '--chrome-ink': n.ink, '--chrome-dim': ink3, '--chrome-hi': n.surface, '--chrome-line': n.line,
    '--chrome-act': n.ink, '--chrome-mark': raw,
    '--display': d.css, '--dw': d.weight, '--dt': d.track, '--dstyle': d.italic ? 'italic' : 'normal', '--body': bodyCss(fonts.body, fonts.google),
    '--r-s': '11px', '--r-m': '13px', '--r-l': '20px', '--r-hero': '26px', '--r-sheet': '24px',
    '--scrim': dark ? 'rgba(2,5,14,.66)' : 'rgba(10,16,34,.5)',
    '--shadow-1': dark ? 'inset 0 1px 0 rgb(255 255 255/.05), 0 14px 30px -16px rgb(0 0 0/.7)' : '0 1px 1px rgb(25 22 50/.05), 0 10px 28px -14px rgb(25 22 50/.22)',
    '--shadow-2': dark ? '0 18px 50px rgba(0,0,0,.55)' : '0 2px 4px rgba(25,22,50,.06), 0 14px 40px rgba(25,22,50,.14)',
  }
}

// ---- Keeping the choice ----------------------------------------------------------------------------------------------
const KEY = 'urpost-look'
const LEGACY = 'urpost-theme'
/** The old six presets map to the nearest season so nobody's earlier choice is lost (guide section 7). */
export const LEGACY_PRESET: Record<string, SeasonId> = { hub: 'ordinary', forest: 'ordinary', navy: 'advent', cobalt: 'advent', ember: 'pentecost', crimson: 'pentecost' }

/** What this browser last knew, so the page paints in the right look before sign-in answers. */
export function loadLook(): Look {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) || 'null')
    if (v?.org && v?.prefs) return { org: { ...DEFAULT_ORG, ...v.org }, prefs: { ...DEFAULT_PREFS, ...v.prefs } }
  } catch { /* storage may be unavailable */ }
  const legacy = legacyChoice()
  if (legacy) return { org: { ...DEFAULT_ORG, colour: LEGACY_PRESET[legacy.id] ?? 'year' }, prefs: { ...DEFAULT_PREFS, mode: legacy.mode } }
  return { org: DEFAULT_ORG, prefs: DEFAULT_PREFS }
}
/** An older per-device choice (before the guide), if one is still saved. */
export function legacyChoice(): { id: string; mode: Mode } | null {
  try {
    const v = JSON.parse(localStorage.getItem(LEGACY) || 'null')
    if (v && typeof v.id === 'string') return { id: v.id, mode: ['auto', 'light', 'dark'].includes(v.mode) ? v.mode : 'auto' }
  } catch { /* nothing saved */ }
  return null
}
export function clearLegacy(): void { try { localStorage.removeItem(LEGACY) } catch { /* optional */ } }

export const resolveMode = (m: Mode): 'light' | 'dark' =>
  m !== 'auto' ? m : window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'

/** Paints the look on the page. `data-theme` always names the resolved mode so the base stylesheet agrees with the tokens. */
export function applyLook(look: Look, tz: string): void {
  const mode = resolveMode(look.prefs.mode)
  const root = document.documentElement
  loadGoogleFaces(look.org.google)
  root.setAttribute('data-theme', mode)
  root.setAttribute('data-motion', look.prefs.motion)
  for (const [k, v] of Object.entries(themeVars(brandFor(look.org, tz), mode, { display: look.org.display_font, body: look.org.body_font, google: look.org.google }))) root.style.setProperty(k, v)
  root.style.fontSize = `${look.prefs.text_size}%`
  root.style.colorScheme = mode
  const meta = document.querySelectorAll('meta[name="theme-color"]')
  meta.forEach((m) => m.setAttribute('content', mode === 'dark' ? NEUTRAL.dark.bg : NEUTRAL.light.bg))
  try { localStorage.setItem(KEY, JSON.stringify(look)) } catch { /* optional */ }
}
