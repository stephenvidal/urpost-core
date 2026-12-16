import { useBackLayer } from './nav'
import { HELP, TOPIC_BY_TITLE } from './help'
import { ROLE_INFO } from './api'
import { StoreCtx } from './store'
import { createPortal } from 'react-dom'
import { createContext, type ReactNode, useCallback, useContext, useEffect, useEffectEvent, useId, useRef, useState } from 'react'

// ---- Icons: one stroke set, so every screen shares weight and corners -----------------------------------
const PATHS = {
  insights: 'M4 4v16h16M9 15v-4M14 15V5M19 15V9',
  compose: 'M13 4H6a3 3 0 0 0-3 3v11a3 3 0 0 0 3 3h11a3 3 0 0 0 3-3v-7M9 15l1-4 8-8a2.1 2.1 0 0 1 3 3l-8 8zM16 5l3 3',
  arrow: 'M4 12h16M14 6l6 6-6 6',
  broadcast: 'M8 6l10 6-10 6zM5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14',
  today: 'M3 11l9-8 9 8M5 9.5V20h14V9.5M10 20v-6h4v6',
  content: 'M7 3h8l4 4v14H7zM15 3v4h4M10 12h6M10 16h6',
  calendar: 'M4 6h16v14H4zM4 10h16M8 3v4M16 3v4',
  library: 'M3 7h6l2 2h10v10H3z',
  channels: 'M12 10.5a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM8 8a5.6 5.6 0 0 0 0 8M16 8a5.6 5.6 0 0 1 0 8M5 5a10 10 0 0 0 0 14M19 5a10 10 0 0 1 0 14',
  people: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-3.5 3-6 6.5-6s6.5 2.5 6.5 6M16 4.5a3.5 3.5 0 0 1 0 6.5M18 14.5c2 .6 3.5 2.5 3.5 5.5',
  plug: 'M9 3v5M15 3v5M6 8h12v4a6 6 0 0 1-12 0zM12 18v3',
  plus: 'M12 5v14M5 12h14',
  check: 'M5 12.5l4.5 4.5L19 7.5',
  chevron: 'M9 6l6 6-6 6',
  x: 'M6 6l12 12M18 6L6 18',
  help: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM9.6 9.6a2.5 2.5 0 1 1 3.6 2.2c-.8.5-1.2 1-1.2 1.8M12 16.8v.2',
  upload: 'M12 16V4M7 9l5-5 5 5M4 16v4h16v-4',
  clock: 'M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z',
  send: 'M21 3L10 14M21 3l-7 18-4-7-7-4z',
  alert: 'M12 4l10 17H2zM12 10v5M12 18v.5',
  out: 'M10 4H5v16h5M15 8l4 4-4 4M19 12H9',
  edit: 'M4 20h4L19 9l-4-4L4 16z',
  file: 'M7 3h8l4 4v14H7z',
  video: 'M3 6h12v12H3zM15 10l6-3v10l-6-3',
  play: 'M7 5v14l12-7z',
  pause: 'M8 5v14M16 5v14',
  image: 'M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M9 9.5a1 1 0 1 0 0 .01',
  link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  shield: 'M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6z',
  sun: 'M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4',
  moon: 'M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z',
  history: 'M4 12a8 8 0 1 0 2.4-5.7L4 8.5M4 4v4.5h4.5M12 8v4l3 2',
  spark: 'M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21',
  search: 'M10.5 4a6.5 6.5 0 1 0 0 13 6.5 6.5 0 0 0 0-13zM15.5 15.5 20 20',
  bell: 'M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2.2 2.2 0 0 0 4 0',
  mail: 'M3 6h18v12H3zM3 7l9 6 9-6',
  text: 'M5 6V4h14v2M12 4v16M9 20h6',
  square: 'M5 5h14v14H5z',
  circle: 'M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16z',
  fade: 'M4 4h16v16H4zM8 4v16M12 4v16M16 4v16',
  undo: 'M9 14L4 9l5-5M4 9h10a6 6 0 0 1 0 12h-3',
  redo: 'M15 14l5-5-5-5M20 9H10a6 6 0 0 0 0 12h3',
  front: 'M8 8h12v12H8zM4 16V4h12',
  back: 'M4 4h12v12H4zM8 20h12V8',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  share: 'M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM6 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM18 22a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8.6 13.5l6.8 4M15.4 6.5l-6.8 4',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3',
  eye: 'M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z',
  eyeoff: 'M3 3l18 18M10.6 5.1A10.7 10.7 0 0 1 12 5c6.4 0 10 7 10 7a17.6 17.6 0 0 1-3.2 4.1M6.6 6.6C3.7 8.5 2 12 2 12s3.6 7 10 7a10 10 0 0 0 5.4-1.6M9.9 9.9a3 3 0 0 0 4.2 4.2',
  alignl: 'M4 6h16M4 10h10M4 14h16M4 18h10',
  alignc: 'M4 6h16M7 10h10M4 14h16M7 18h10',
  alignr: 'M4 6h16M10 10h10M4 14h16M10 18h10',
  brush: 'M4 20c3 0 5-2 5-4.5a2.5 2.5 0 0 0-5 0c0 1.5-1 2.5-2 2.5M8.5 13.5L19 3l2 2-10.5 10.5',
  home: 'M3 11l9-8 9 8M5 9.5V20h14V9.5M10 20v-6h4v6',
  settings: 'M4 7h10M18 7h2M4 17h2M10 17h10M16 4v6M8 14v6',
  studio: 'M12 3l2.2 4.6 5 .7-3.6 3.5.9 5L12 14.4 7.5 16.8l.9-5L4.8 8.3l5-.7z',
  bin: 'M4 7h16M6 7l1 13h10l1-13M9 7V4h6v3M9 12l3 3 3-3M12 15V9',
  key: 'M14.5 9.5a4.5 4.5 0 1 0-1.3 3.2L21 20.5V17h-2.5v-2.5H16l-2.8-2.8M8.5 9.5h.01',
} as const
export type IconName = keyof typeof PATHS

export function Icon({ name, size = 22, stroke = 1.8 }: { name: IconName; size?: number; stroke?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={stroke}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  )
}

// ---- The urPost mark: a "u" that holds the post (gold) until it goes out. Same drawing as public/favicon.svg -
const U_PATH = 'M140 139v118a116 116 0 0 0 232 0V139'

export function Logo({ size = 36 }: { size?: number }) {
  const id = `lg${useId().replace(/:/g, '')}`
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 512 512" aria-hidden="true">
      <defs><linearGradient id={id} x1="0" y1="0" x2="1" y2="1"><stop offset="0" stopColor="#1f3870" /><stop offset="1" stopColor="#0f1b3a" /></linearGradient></defs>
      <rect width="512" height="512" rx="116" fill={`url(#${id})`} />
      <path d={U_PATH} fill="none" stroke="#fff" strokeWidth="58" strokeLinecap="round" />
      <circle cx="256" cy="251" r="42" fill="#e2b45c" />
    </svg>
  )
}

/** The church's own logo (a library picture) when white label has one, else the urPost mark. */
export function OrgMark({ logoId, size = 36, name = '' }: { logoId: number | null; size?: number; name?: string }) {
  const [bad, setBad] = useState(false)
  if (!logoId || bad) return <Logo size={size} />
  return <img className="logo org-logo" src={`/api/library/${logoId}/file`} width={size} height={size} alt={name ? `${name} logo` : ''} onError={() => setBad(true)} />
}

/** The mark without its tile, in the text colour: for faint watermarks. */
export function LogoGlyph({ size = 120, className = '' }: { size?: number; className?: string }) {
  return (
    <svg className={className} width={size} height={size} viewBox="96 96 320 320" fill="none" aria-hidden="true">
      <path d={U_PATH} stroke="currentColor" strokeWidth="58" strokeLinecap="round" />
      <circle cx="256" cy="251" r="42" fill="currentColor" />
    </svg>
  )
}

export function Wordmark({ size = 36 }: { size?: number }) {
  return <span className="wordmark"><Logo size={size} /><span style={{ fontSize: size * 0.56 }}>ur<b>Post</b></span></span>
}

// ---- Small pieces -----------------------------------------------------------------------------------------
export type Tone = 'ok' | 'warn' | 'bad' | 'gold' | 'live' | ''

export const Pill = ({ tone = '', children }: { tone?: Tone; children: ReactNode }) => <span className={`pill ${tone}`}>{children}</span>

export function Avatar({ name }: { name: string }) {
  const parts = name.trim().split(/[\s@.]+/).filter(Boolean)
  return <span className="avatar" aria-hidden="true">{((parts[0]?.[0] ?? '?') + (parts[1]?.[0] ?? '')).toUpperCase()}</span>
}

export function Glyph({ name, tone = '' }: { name: IconName; tone?: Tone }) {
  return <span className={`glyph ${tone}`}><Icon name={name} size={20} /></span>
}

// ---- Platform marks: same-named channels on different platforms must never look alike -------------------
const PLATFORMS: Record<string, { label: string; bg: string; fg: string; node: ReactNode }> = {
  youtube: { label: 'YouTube', bg: '#e62117', fg: '#fff', node: <path d="M10 8.6v6.8l6-3.4z" fill="currentColor" stroke="none" /> },
  facebook: { label: 'Facebook', bg: '#1877f2', fg: '#fff', node: <path d="M13.4 21v-7.6h2.5l.4-3h-2.9V8.6c0-.9.3-1.4 1.5-1.4h1.5V4.5c-.3 0-1.2-.1-2.2-.1-2.2 0-3.7 1.3-3.7 3.8v2.2H8v3h2.5V21z" fill="currentColor" stroke="none" /> },
  instagram: { label: 'Instagram', bg: 'linear-gradient(135deg,#f9a03f,#e1306c 55%,#7b3fe4)', fg: '#fff', node: <><rect x="5.5" y="5.5" width="13" height="13" rx="4" /><circle cx="12" cy="12" r="3" /><path d="M16 8h.01" /></> },
  rtmp: { label: 'Custom stream', bg: '#475569', fg: '#fff', node: <path d="M8.5 9a4.6 4.6 0 0 0 0 6M15.5 9a4.6 4.6 0 0 1 0 6M12 11.2a.8.8 0 1 0 0 1.6.8.8 0 0 0 0-1.6z" /> },
  test: { label: 'Test', bg: '#94a3b8', fg: '#fff', node: <path d="M7 12.5l3.2 3.2L17 8.8" /> },
}
const platformOf = (key?: string) => PLATFORMS[key ?? ''] ?? { label: key || 'Channel', bg: '#64748b', fg: '#fff', node: <path d="M12 7v10M7 12h10" /> }

/** The platform's mark in a small rounded tile. Always paired with the platform's name for screen readers. */
export function PlatformMark({ provider, size = 28 }: { provider?: string; size?: number }) {
  const p = platformOf(provider)
  return (
    <span className="pmark" role="img" aria-label={p.label} title={p.label} style={{ width: size, height: size, background: p.bg, color: p.fg }}>
      <svg width={size * 0.78} height={size * 0.78} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{p.node}</svg>
    </span>
  )
}

/** A channel's name led by its platform mark. `label` adds the platform's name as small text (for pickers). */
export function ChannelTag({ provider, name, label = false, size = 22 }: { provider?: string; name: string; label?: boolean; size?: number }) {
  return (
    <span className="ctag" title={`${name} · ${platformOf(provider).label}`}>
      <PlatformMark provider={provider} size={size} />
      {label
        ? <span className="ctag-text"><span className="ctag-name wrap">{name}</span><span className="ctag-kind">{platformOf(provider).label}</span></span>
        : <span className="ctag-name">{name}</span>}
    </span>
  )
}

/** Set by a page that shows another page inside one of its tabs (Settings › AI providers shows Ask urPost and AI pictures):
 *  the inner page's own heading is left out, and only its actions stay, so a page has exactly one title. */
export const EmbeddedCtx = createContext(false)
export const Embedded = ({ children }: { children: ReactNode }) => <EmbeddedCtx.Provider value={true}>{children}</EmbeddedCtx.Provider>

/** Every page starts the same way: an optional eyebrow, the title, one optional sentence, and actions on the right. */
export function PageHead({ eyebrow, title, lede, help, children }: { eyebrow?: string; title: string; lede?: ReactNode; help?: string; children?: ReactNode }) {
  const topic = help ?? TOPIC_BY_TITLE[title]
  const embedded = useContext(EmbeddedCtx)
  if (embedded) return (lede || children) ? (
    <div className="embed-head">{lede && <p className="lede">{lede}</p>}{children && <div className="toolbar">{children}</div>}</div>
  ) : null
  return (
    <header className="page-head">
      <div className="page-head-text">
        {eyebrow && <p className="eyebrow">{eyebrow}</p>}
        <h1 className="h-page"><TitleHelp text={title} topic={topic} /></h1>
        {lede && <p className="lede">{lede}</p>}
      </div>
      {children && <div className="page-head-acts">{children}</div>}
    </header>
  )
}

/** A title with its help mark. The last word and the mark never split, so the mark can't end up on a line of its own. */
export function TitleHelp({ text, topic }: { text: string; topic?: string }) {
  if (!topic || !HELP[topic]) return <>{text}</>
  const i = text.lastIndexOf(' ')
  return <>{text.slice(0, i + 1)}<span className="nowrap">{text.slice(i + 1)}<HelpButton topic={topic} /></span></>
}

/** A small question mark in a circle. It opens a short explanation of the page or tab it sits beside, worded for the role
 *  of whoever is signed in. */
export function HelpButton({ topic, label }: { topic: string; label?: string }) {
  const [open, setOpen] = useState(false)
  const t = HELP[topic]
  if (!t) return null
  return (
    <>
      <button type="button" className="help-btn" aria-label={`Help: ${label ?? t.title}`} title="How this works" onClick={() => setOpen(true)}><Icon name="help" size={20} /></button>
      {open && <HelpSheet topic={topic} onClose={() => setOpen(false)} />}
    </>
  )
}

const TIER: Record<string, 'admin' | 'producer' | 'limited'> = { owner: 'admin', admin: 'admin', producer: 'producer', contributor: 'producer', reviewer: 'limited', viewer: 'limited', monitor: 'limited' }

export function HelpSheet({ topic, onClose }: { topic: string; onClose: () => void }) {
  const store = useContext(StoreCtx)
  const role = store?.me.role ?? 'viewer'
  const t = HELP[topic]
  const info = ROLE_INFO[role]
  const mine = t[TIER[role] ?? 'limited'] ?? (info ? info.does : '')
  return (
    <Sheet title={t.title} eyebrow="How this works" onClose={onClose}>
      <div className="stack help-body">
        <p>{t.what}</p>
        <ol className="help-steps">{t.how.map((h, i) => <li key={i}>{h}</li>)}</ol>
        {mine && <div className="help-role"><p className="eyebrow">For you{info ? ` · ${info.label}` : ''}</p><p>{mine}</p></div>}
        {t.tip && <p className="faint">Tip: {t.tip}</p>}
      </div>
    </Sheet>
  )
}

export function Section({ title, count, help, children }: { title: string; count?: number | string; help?: string; children: ReactNode }) {
  return (
    <section>
      <div className="h-sec"><h2>{title}</h2>{help && <HelpButton topic={help} label={title} />}{count !== undefined && <span className="count num">{count}</span>}</div>
      {children}
    </section>
  )
}

/** The one tab bar: every page with tabs (Services, Posts, Studio, a service, Settings pages with parts) uses it, so tabs
 *  look and size the same everywhere. A `dot` marks a tab that needs a look (amber), is broken (red) or is fine (green). */
export type TabItem<T extends string> = { id: T; label: string; dot?: 'ok' | 'warn' | 'bad' | null }
export function Tabs<T extends string>({ tabs, value, onChange, label }: { tabs: TabItem<T>[]; value: T; onChange: (t: T) => void; label: string }) {
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}>
          {t.label}{t.dot && <span className={`dot ${t.dot}`} aria-hidden="true" />}
        </button>
      ))}
    </div>
  )
}

/** A card: the surface, its radius and the one padding every card has. `flush` is for a card that holds a list of rows. */
export function Card({ title, help, flush = false, className = '', children }: { title?: ReactNode; help?: string; flush?: boolean; className?: string; children: ReactNode }) {
  return (
    <section className={`card ${flush ? 'flush' : 'pad'} stack ${className}`.trim()}>
      {title && <h2 className="h-card">{title}{help && <HelpButton topic={help} />}</h2>}
      {children}
    </section>
  )
}

/** One line in a list: a mark, a title, a detail line and what to do. As a button when the whole line opens something. */
export function Line({ icon, tone = '', title, detail, end, onClick }: { icon?: IconName; tone?: Tone; title: ReactNode; detail?: ReactNode; end?: ReactNode; onClick?: () => void }) {
  const body = <>
    {icon && <Glyph name={icon} tone={tone} />}
    <span className="row-main"><span className="row-title">{title}</span>{detail && <span className="faint">{detail}</span>}</span>
    {end ?? (onClick ? <span className="chev"><Icon name="chevron" size={20} /></span> : null)}
  </>
  return onClick ? <button className="row" onClick={onClick}>{body}</button> : <div className="row">{body}</div>
}

export function Empty({ icon, title, children, action }: { icon: IconName; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <LogoGlyph className="wm" />
      <Glyph name={icon} />
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

export function Skeleton({ rows = 3, height = 64 }: { rows?: number; height?: number }) {
  return (
    <div className="stack" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skel" style={{ height }} />)}
    </div>
  )
}

export function Notice({ tone = '', children }: { tone?: Tone; children: ReactNode }) {
  return <div className={`notice ${tone}`} role={tone === 'bad' ? 'alert' : undefined}><Icon name={tone === 'ok' ? 'check' : 'alert'} size={18} /><div>{children}</div></div>
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>
}

// The path a piece of content takes. Each node is true or not; nothing here is decoration.
export function Path({ steps }: { steps: { label: string; done: boolean }[] }) {
  const now = steps.findIndex((s) => !s.done)
  return (
    <div className="path" role="img" aria-label={steps.map((s) => `${s.label}${s.done ? ' done' : ''}`).join(', ')}>
      {steps.map((s, i) => (
        <span key={s.label} style={{ display: 'contents' }}>
          {i > 0 && <span className={`bar ${s.done || i <= now - 1 ? 'done' : ''}`} />}
          <span className={`node ${s.done ? 'done' : i === now ? 'now' : ''}`}>
            <span className="dot"><Icon name="check" size={11} stroke={3.2} /></span>
            <span className="label">{s.label}</span>
          </span>
        </span>
      ))}
    </div>
  )
}

// ---- Sheet ------------------------------------------------------------------------------------------------
/** Renders nothing; while mounted, the browser's Back calls `onBack` (close this overlay) instead of leaving the page. */
export function BackLayer({ onBack }: { onBack: () => void }) {
  useBackLayer(true, onBack)
  return null
}

export function Sheet({ title, eyebrow, onClose, children }: { title: string; eyebrow?: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  useBackLayer(true, onClose)
  // Polling can replace the callback while a person types. Manage focus only on mount and unmount.
  const close = useEffectEvent(onClose)
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null
    if (!ref.current?.contains(document.activeElement)) ref.current?.focus()
    const key = (e: KeyboardEvent) => e.key === 'Escape' && close()
    document.addEventListener('keydown', key)
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.removeEventListener('keydown', key)
      document.body.style.overflow = overflow
      prev?.focus?.()
    }
  }, [])
  // Rendered on the page body, not where it was opened: a sheet opened from inside a title (the help mark) must not inherit the title's type.
  return createPortal(
    <div className="layer" role="dialog" aria-modal="true" aria-label={title}>
      <button className="scrim" aria-label="Close" onClick={onClose} tabIndex={-1} />
      <div className="sheet" ref={ref} tabIndex={-1}>
        <span className="grip" />
        <div className="sheet-head">
          <div>{eyebrow && <p className="eyebrow">{eyebrow}</p>}<h2>{title}</h2></div>
          <button className="icon-btn" aria-label="Close" onClick={onClose}><Icon name="x" /></button>
        </div>
        {children}
      </div>
    </div>,
    document.body,
  )
}

// ---- Toasts -----------------------------------------------------------------------------------------------
export type ToastAction = { label: string; run: () => void | Promise<unknown> }
type ToastFn = (message: string, tone?: 'bad', action?: ToastAction) => void
const ToastCtx = createContext<ToastFn>(() => {})
export const useToast = () => useContext(ToastCtx)

export function Toasts({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<{ id: number; message: string; tone?: 'bad'; action?: ToastAction }[]>([])
  const push = useCallback<ToastFn>((message, tone, action) => {
    const id = Date.now() + Math.random()
    setItems((c) => [...c, { id, message, tone, action }])
    window.setTimeout(() => setItems((c) => c.filter((t) => t.id !== id)), action ? 10_000 : tone === 'bad' ? 6000 : 3200)
  }, [])
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => <div key={t.id} className={`toast ${t.tone ?? ''}`}><Icon name={t.tone === 'bad' ? 'alert' : 'check'} size={18} /><span className="toast-text">{t.message}</span>
          {t.action && <button className="toast-act" onClick={() => { setItems((c) => c.filter((x) => x.id !== t.id)); void t.action!.run() }}>{t.action.label}</button>}</div>)}
      </div>
    </ToastCtx.Provider>
  )
}

// ---- Data and actions -------------------------------------------------------------------------------------
export function useLoad<T>(fn: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const fnRef = useRef(fn)
  fnRef.current = fn
  const reload = useCallback(async () => {
    try {
      setData(await fnRef.current())
      setError('')
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
  }, [])
  useEffect(() => { void reload() }, [reload])
  return { data, error, reload }
}

/** Runs an action, shows its failure as a toast, and tells the caller whether it worked. */
export function useDo() {
  const toast = useToast()
  const [busy, setBusy] = useState(false)
  const running = useRef(false)  // a second tap before the first answer is ignored, not sent again
  const run = useCallback(async <T,>(fn: () => Promise<T>, done?: string): Promise<T | undefined> => {
    if (running.current) return undefined
    running.current = true
    setBusy(true)
    try {
      const r = await fn()
      if (done) toast(done)
      return r
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), 'bad')
    } finally {
      running.current = false
      setBusy(false)
    }
  }, [toast])
  return { busy, run }
}

export function useNow(everyMs = 30_000) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), everyMs)
    return () => window.clearInterval(t)
  }, [everyMs])
  return now
}

// ---- Time, always in the organization's zone --------------------------------------------------------------
export const fmt = (iso: string, tz: string, o: Intl.DateTimeFormatOptions) => new Date(iso).toLocaleString('en-US', { timeZone: tz, ...o })
export const dayKey = (iso: string, tz: string) => new Date(iso).toLocaleDateString('en-CA', { timeZone: tz })
export const timeOf = (iso: string, tz: string) => fmt(iso, tz, { hour: 'numeric', minute: '2-digit' })
export const dateLong = (iso: string, tz: string) => fmt(iso, tz, { weekday: 'long', month: 'long', day: 'numeric' })
export const dateShort = (iso: string, tz: string) => fmt(iso, tz, { month: 'short', day: 'numeric' })

export function countdown(toMs: number, nowMs: number) {
  const s = Math.max(0, Math.floor((toMs - nowMs) / 1000))
  return { days: Math.floor(s / 86400), hours: Math.floor((s % 86400) / 3600), minutes: Math.floor((s % 3600) / 60), past: toMs <= nowMs }
}

export const bytes = (n: number) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n >= 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`)

// The other way: an instant as the wall-clock time a datetime-local input shows for the organization's zone.
export function isoToZoned(iso: string, tz: string): string {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })
    .formatToParts(new Date(iso)).map((x) => [x.type, x.value]))
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`
}

// Turns a wall-clock time typed for the organization's zone ("2026-10-25T19:30") into the real instant.
export function zonedToIso(local: string, tz: string): string {
  const [d, t] = local.split('T')
  const [y, mo, da] = d.split('-').map(Number)
  const [h, mi] = t.split(':').map(Number)
  const asUtc = Date.UTC(y, mo - 1, da, h, mi)
  const offset = (ts: number) => {
    const p = Object.fromEntries(new Intl.DateTimeFormat('en-US', { timeZone: tz, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric', second: 'numeric' })
      .formatToParts(new Date(ts)).map((x) => [x.type, Number(x.value)]))
    return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second) - ts
  }
  let guess = asUtc - offset(asUtc)
  guess = asUtc - offset(guess)  // second pass settles zones whose offset changes near this time
  return new Date(guess).toISOString()
}

/** Writing with a little Markdown (headings, lists, quotes, bold, italic), shown as text, never as HTML. */
export function Prose({ text }: { text: string }) {
  const inline = (t: string, k: string): ReactNode[] =>
    t.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/g).filter(Boolean).map((p, i) =>
      p.startsWith('**') ? <strong key={`${k}${i}`}>{p.slice(2, -2)}</strong> : p.startsWith('*') && p.endsWith('*') && p.length > 2 ? <em key={`${k}${i}`}>{p.slice(1, -1)}</em> : p)
  const out: ReactNode[] = []
  let list: string[] = []
  const flush = () => { if (list.length) { const items = list; list = []; out.push(<ul key={`u${out.length}`}>{items.map((x, i) => <li key={i}>{inline(x, `l${i}`)}</li>)}</ul>) } }
  text.split('\n').forEach((raw, n) => {
    const l = raw.trim()
    const b = /^[-*]\s+(.*)$/.exec(l)
    if (b) { list.push(b[1]); return }
    flush()
    const h = /^(#{1,3})\s+(.*)$/.exec(l)
    if (!l) return
    if (h) out.push(<p key={n} className={`prose-h${h[1].length}`}>{inline(h[2], `h${n}`)}</p>)
    else if (l.startsWith('>')) out.push(<blockquote key={n}>{inline(l.replace(/^>\s?/, ''), `q${n}`)}</blockquote>)
    else out.push(<p key={n}>{inline(l, `p${n}`)}</p>)
  })
  flush()
  return <div className="prose">{out}</div>
}

/** Permanent delete, behind a plain-words confirm. `what` says what goes and what stays. */
export function DeleteForGood({ name, what, onDelete, disabled }: { name: string; what: ReactNode; onDelete: () => Promise<unknown>; disabled?: boolean }) {
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  return (
    <div className="danger-zone stack-s">
      <p className="eyebrow">Delete for good</p>
      {confirm ? (
        <>
          <p className="muted">{what}</p>
          <p className="body-text"><strong>This can't be undone.</strong></p>
          <div className="cluster">
            <button className="btn danger" disabled={busy || disabled} onClick={async () => { setBusy(true); try { await onDelete() } finally { setBusy(false) } }}>Yes, delete {name}</button>
            <button className="btn" onClick={() => setConfirm(false)}>Keep it</button>
          </div>
        </>
      ) : <div><button className="btn quiet danger" disabled={disabled} onClick={() => setConfirm(true)}><Icon name="bin" size={16} />Delete for good</button></div>}
    </div>
  )
}

/** "Delete all" for an archive list: a plain-words confirm first, so a tap never wipes a list by accident. */
export function DeleteAll({ count, what, onDelete }: { count: number; what: ReactNode; onDelete: () => Promise<unknown> }) {
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  if (!confirm) return <div><button className="btn sm quiet danger" onClick={() => setConfirm(true)}><Icon name="bin" size={16} />Delete all ({count})</button></div>
  return (
    <div className="danger-zone stack-s">
      <p className="body-text">{what}</p>
      <p className="body-text"><strong>This can't be undone.</strong></p>
      <div className="cluster">
        <button className="btn danger" disabled={busy} onClick={async () => { setBusy(true); try { await onDelete(); setConfirm(false) } finally { setBusy(false) } }}>Yes, delete all {count}</button>
        <button className="btn" onClick={() => setConfirm(false)}>Keep them</button>
      </div>
    </div>
  )
}
