import { api, can, type LimitMeter, type LimitsReport, type PartState, type StatusPart } from '../api'
import { useStore } from '../store'
import { dateShort, Glyph, Icon, Notice, PageHead, Pill, Section, Skeleton, timeOf, useDo, useLoad, useNow, type IconName, type Tone } from '../ui'

const GB = 1024 ** 3

export function amount(v: number, unit: LimitMeter['unit']) {
  if (unit === 'bytes') return v >= GB ? `${(v / GB).toFixed(1)} GB` : `${Math.round(v / 1024 ** 2)} MB`
  if (unit === 'usd') return `US$${v.toFixed(2)}`
  return `${Math.round(v).toLocaleString()} ${unit}`
}

/** "3 min ago", "2 h ago", or a date: when a part last showed life. */
export function ago(iso: string | null, now: number, tz: string) {
  if (!iso) return 'Never'
  const s = Math.max(0, (now - +new Date(iso)) / 1000)
  if (s < 90) return 'Just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 36 * 3600) return `${Math.round(s / 3600)} h ago`
  return `${dateShort(iso, tz)}, ${timeOf(iso, tz)}`
}

const TONE: Record<LimitMeter['level'], Tone> = { ok: 'ok', near: 'warn', over: 'warn' }
const PART: Record<PartState, { tone: Tone; word: string; icon: IconName }> = {
  ok: { tone: 'ok', word: 'Working', icon: 'check' },
  quiet: { tone: 'warn', word: 'Quiet', icon: 'clock' },
  off: { tone: '', word: 'Off', icon: 'x' },
  broken: { tone: 'bad', word: 'Needs a look', icon: 'alert' },
}

function Meter({ m, onMeasure, onOpen, busy }: { m: LimitMeter; onMeasure?: () => void; onOpen?: () => void; busy: boolean }) {
  const pct = m.pct ?? 0
  const unset = m.set === false
  return (
    <div className={`limit ${m.level}`}>
      <div className="limit-head">
        <span className="row-title">{m.label}</span>
        {unset ? <Pill>Not set up</Pill> : m.measured === false ? <Pill>Measuring</Pill> : <Pill tone={TONE[m.level]}>{m.pct === null ? '—' : `${Math.round(pct)}%`}</Pill>}
      </div>
      <span className="meter" role="meter" aria-label={m.label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(pct)}><span style={{ width: `${Math.min(100, pct)}%` }} /></span>
      {!unset && m.measured !== false && <p className="limit-num"><span className="num">{m.unit === 'units' || m.unit === 'pictures' ? Math.round(m.used).toLocaleString() : amount(m.used, m.unit)}</span> of <span className="num">{amount(m.limit, m.unit)}</span>{m.period === 'day' ? ' today' : m.period === 'month' ? ' this month' : ''}</p>}
      {m.note && <p className="faint">{m.note}</p>}
      {m.level !== 'ok' && <p className="warn-ink limit-why">{m.level === 'over' ? 'At 95% or more. An alert was sent.' : 'Past 80%. Worth a look before it fills.'}</p>}
      {m.error && m.measured && <p className="faint">Last try: {m.error}</p>}
      {(onMeasure || onOpen) && <div className="row-actions">
        {onOpen && <button className="btn sm" onClick={onOpen}>See what uses it</button>}
        {onMeasure && <button className="btn sm" disabled={busy} onClick={onMeasure}><Icon name="history" size={16} />Measure now</button>}
      </div>}
    </div>
  )
}

function PartRow({ p, now, tz }: { p: StatusPart; now: number; tz: string }) {
  const s = PART[p.state]
  return (
    <div className="row part-row">
      <Glyph name={s.icon} tone={s.tone} />
      <span className="row-main">
        <span className="row-title">{p.label}</span>
        <span className="faint">{p.detail}</span>
      </span>
      <span className="part-side">
        <Pill tone={s.tone}>{s.word}</Pill>
        <span className="faint num">{p.state === 'off' && !p.last_at ? '' : ago(p.last_at, now, tz)}</span>
      </span>
    </div>
  )
}

export function LimitsScreen() {
  const { me, go } = useStore()
  const now = useNow()
  const { data, error, reload } = useLoad(() => api.limits())
  const { busy, run } = useDo()
  const groups = data ? groupParts(data) : []
  return (
    <>
      <PageHead title="Limits and status" lede="How close the church is to each free or set limit, and when each part of urPost last showed it was working. This page only reads." />
      {error && <Notice tone="bad">{error}</Notice>}
      {!data && !error && <Skeleton rows={3} height={96} />}
      {data && (
        <>
          {(data.broken.length > 0 || data.near.length > 0) && (
            <Notice tone={data.broken.length ? 'bad' : 'warn'}>
              {data.broken.length > 0 && <>{data.broken.length === 1 ? 'One part needs' : `${data.broken.length} parts need`} a look. </>}
              {data.near.length > 0 && <>{data.near.length === 1 ? 'One limit is' : `${data.near.length} limits are`} past {data.thresholds.near}%.</>}
            </Notice>
          )}
          <Section title="Limits" help="limits">
            <div className="limits-grid">
              {data.meters.map((m) => <Meter key={m.key} m={m} busy={busy} onOpen={m.key === 'disk' || m.key === 'r2' ? () => go('storage') : undefined}
                onMeasure={m.key === 'r2' && m.set !== false && can(me, 'library.settings') ? () => void run(async () => { const r = await api.measureR2(); await reload(); if (!r.ok) throw new Error(r.error || 'R2 did not answer') }, 'Measured') : undefined} />)}
            </div>
            <p className="faint">Amber at {data.thresholds.near}%. At {data.thresholds.over}% an alert goes to your phone, once a day for YouTube, once a month for the AI limits, and again for storage only after it has dropped back. Red is kept for something broken.</p>
          </Section>
          {groups.map(([title, parts]) => (
            <Section key={title} title={title}>
              <div className="list">{parts.map((p) => <PartRow key={p.key} p={p} now={now} tz={me.org.timezone} />)}</div>
            </Section>
          ))}
        </>
      )}
    </>
  )
}

function groupParts(r: LimitsReport): [string, StatusPart[]][] {
  const out = new Map<string, StatusPart[]>()
  for (const p of r.parts) {
    const g = p.group || 'Running parts'
    out.set(g, [...(out.get(g) ?? []), p])
  }
  return [...out]
}

/** Home: one quiet line when a limit is past 80% or a part is broken. Only for those who may open the page. */
export function LimitsNote({ always = false }: { always?: boolean }) {
  const { me, go } = useStore()
  const { data } = useLoad(() => (can(me, 'limits.read') ? api.limits() : Promise.resolve(null)))
  if (data && always && !data.near.length && !data.broken.length) return (
    <button className="card limits-note ok" onClick={() => go('health')}>
      <Glyph name="check" tone="ok" />
      <span className="row-main">
        <span className="row-title">Everything is working</span>
        <span className="muted">{data.parts.length} parts answered · nothing near a limit</span>
      </span>
      <span className="chev"><Icon name="chevron" size={20} /></span>
    </button>
  )
  if (!data || (!data.near.length && !data.broken.length)) return null
  const near = data.meters.filter((m) => data.near.includes(m.key))
  const broken = data.parts.filter((p) => p.state === 'broken')
  const words = [
    ...broken.map((p) => `${p.label} needs a look`),
    ...near.map((m) => `${m.label} at ${Math.round(m.pct ?? 0)}%`),
  ]
  return (
    <button className={`card limits-note ${broken.length ? 'bad' : 'warn'}`} onClick={() => go('health')}>
      <Glyph name={broken.length ? 'alert' : 'shield'} tone={broken.length ? 'bad' : 'warn'} />
      <span className="row-main">
        <span className="row-title">{broken.length ? 'Something needs a look' : 'Nearly at a limit'}</span>
        <span className="muted">{words.slice(0, 3).join(' · ')}{words.length > 3 ? ` · ${words.length - 3} more` : ''}</span>
      </span>
      <span className="chev"><Icon name="chevron" size={20} /></span>
    </button>
  )
}
