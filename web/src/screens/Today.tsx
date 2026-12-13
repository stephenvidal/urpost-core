import { lazy, Suspense, useState } from 'react'
import { api, can, expiringSoon, expiryWords } from '../api'
import { LearningReminder } from '../workspace/Learning'
import { TeamWork } from '../workspace/Team'
import { OnAirBar } from './LiveStatus'
import { useReadiness } from './Readiness'
import { LimitsNote } from './Limits'
import { deliverySummary, needsPerson, useStore, type Open, type SvcPage, type Tab } from '../store'
import { TitleHelp, ChannelTag, countdown, dateLong, dateShort, Empty, Glyph, Icon, Pill, Section, Skeleton, timeOf, useLoad, useNow, type IconName, type Tone } from '../ui'

const ReviewSheet = lazy(() => import('./Review').then(m => ({ default: m.ReviewSheet })))
const OpenSlot = lazy(() => import('./Services').then(m => ({ default: m.OpenSlot })))
const PlanBSheet = lazy(() => import('./PlanB').then(m => ({ default: m.PlanBSheet })))

type Need = { dismiss?: () => void; key: string; tone: Tone; icon: IconName; label: string; title: string; detail: string; onClick: () => void }

function Idle() {
  const { me, go } = useStore()
  return (
    <section className="hero idle" aria-label="Next up">
      <p className="eyebrow">Next up</p>
      <h2>Nothing is scheduled</h2>
      <p className="when">Approved content you schedule will count down here.</p>
      {can(me, 'schedule.edit') && <div><button className="btn primary" onClick={() => go('services', { schedule: true })}><Icon name="plus" size={18} />Schedule a service</button></div>}
    </section>
  )
}

/** An empty calendar can already have a date to prepare. Keep the same edit and upload paths as Services. */
function NextDate({ empty = false }: { empty?: boolean }) {
  const { me } = useStore()
  const dates = useLoad(() => api.series())
  if (!dates.data && !dates.error) return empty ? <Skeleton rows={2} /> : null
  const first = (dates.data ?? []).filter((s) => s.active)
    .flatMap((s) => s.slots.filter((x) => x.status === 'open' && !x.chosen && +new Date(x.scheduled_at) > Date.now()).map((x) => ({ x, s })))
    .sort((a, b) => a.x.scheduled_at.localeCompare(b.x.scheduled_at))[0]
  if (!first) return empty ? <Idle /> : null
  return (
    <Section title="Prepare a service">
      <span className="faint">{dateLong(first.x.scheduled_at, me.org.timezone)} · Waiting for a recording</span>
      <div className="list"><Suspense fallback={<Skeleton rows={1} />}><OpenSlot {...first} reload={dates.reload} compact /></Suspense></div>
    </Section>
  )
}

export function TodayScreen() {
  const { me, content, entries, channels, ready, go, refresh } = useStore()
  const dismiss = async (id: number) => { try { await api.acknowledgeEntry(id); await refresh() } catch { /* the sheet explains why when it can't */ } }
  const [reviewing, setReviewing] = useState<number | null>(null)
  const [more, setMore] = useState(false)
  const [planB, setPlanB] = useState<number | null>(null)
  const now = useNow()
  const tz = me.org.timezone
  const byId = new Map(content.map((c) => [c.id, c]))
  const title = (e: typeof entries[number]) => {
    const c = byId.get(e.content_id)
    return c?.revisions.find((r) => r.rev === e.rev)?.title || c?.title || `Content ${e.content_id}`
  }
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const tag = (id: number, size = 20) => <ChannelTag key={id} provider={channels.find((c) => c.id === id)?.provider} name={channelName(id)} size={size} />
  const sb = useLoad(() => (can(me, 'schedule.edit') ? api.streambox().catch(() => null) : Promise.resolve(null)))

  const hour = Number(new Date(now).toLocaleString('en-US', { timeZone: tz, hour: 'numeric', hourCycle: 'h23' }))
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  const first = (me.name || me.email).split(/[\s@]/)[0]

  const upcoming = entries.filter((e) => e.status === 'scheduled').sort((a, b) => +new Date(a.scheduled_at) - +new Date(b.scheduled_at))
  const next = upcoming.find((e) => e.live) ?? upcoming[0]
  const nextContent = next ? content.find((c) => c.id === next.content_id) : undefined
  const week = upcoming.filter((e) => +new Date(e.scheduled_at) - now < 7 * 86_400_000)
  const cd = next ? countdown(+new Date(next.scheduled_at), now) : null
  const ready2 = useReadiness(next?.live ? next : null, next?.live ? nextContent : undefined, setReviewing, true)
  const openService = (id: number, svc?: SvcPage) => go('service', { content: id, svc })

  // Needs you: one inbox for everything waiting on this person. Each approval opens the exact revision to approve.
  const needs: Need[] = []
  const attention = new Set(entries.filter((e) => needsPerson(e, now)).map((e) => e.content_id))
  const blockers = ready2.missing.filter((m) => ['video', 'channels', 'logins', 'approved'].includes(m.key))
  if (next?.live && nextContent && blockers.length && !attention.has(next.content_id)) {
    attention.add(next.content_id)
    needs.push({ key: 'ready', tone: 'warn', icon: 'clock', label: 'Check the scheduled service', title: title(next),
      detail: blockers.map((m) => m.label).join(' · '), onClick: () => openService(nextContent.id) })
  }
  for (const e of entries) {
    const unknown = e.deliveries.filter((d) => d.status === 'unknown')
    const summary = deliverySummary(e)
    const open = () => go('services', { entry: e.id })
    if (unknown.length) needs.push({ key: `u${e.id}`, tone: 'bad', icon: 'alert', label: 'Check the channel', title: title(e),
      detail: `${summary} · ${unknown.map((d) => channelName(d.channel_id)).join(', ')}`, onClick: open })
    else if (e.status === 'held') needs.push({ key: `h${e.id}`, tone: 'warn', icon: 'clock', label: 'Held, pick a new time', title: title(e), detail: e.note ?? '', onClick: open })
    else if ((e.status === 'failed' || e.status === 'partial') && needsPerson(e, now)) needs.push({ dismiss: can(me, 'schedule.edit') ? () => void dismiss(e.id) : undefined,
      key: `f${e.id}`, tone: 'bad', icon: 'alert', label: e.status === 'partial' ? 'Partly sent' : 'Did not send', title: title(e),
      detail: summary || e.note || '', onClick: open })
  }
  if (can(me, 'content.approve')) {
    const candidates = content.filter((x) => !x.archived_at && (!attention.has(x.id) || x.kind !== 'broadcast'))
    candidates.sort((a, b) => Number(b.id === next?.content_id) - Number(a.id === next?.content_id))
    for (const c of candidates) {
      const last = c.revisions[c.revisions.length - 1]
      if (last.approved) continue
      const booked = c.airs?.state === 'scheduled' ? c.airs : undefined
      needs.push({ key: `a${c.id}`, tone: 'warn', icon: 'check', label: `Review revision ${last.rev}`, title: c.title || `Content ${c.id}`,
        detail: booked ? `Revision ${booked.rev} stays scheduled for ${dateShort(booked.at, tz)}, ${timeOf(booked.at, tz)}.` : last.body.slice(0, 90),
        onClick: () => setReviewing(c.id) })
    }
  }
  if (can(me, 'channels.manage')) {
    for (const ch of channels) if (ch.status === 'error') needs.push({ key: `c${ch.id}`, tone: 'bad', icon: 'channels', label: 'Login needs attention', title: ch.name, detail: ch.last_error ?? '', onClick: () => go('channels') })
    else if (ch.status === 'connected' && expiringSoon(ch)) needs.push({ key: `x${ch.id}`, tone: 'warn', icon: 'clock', label: expiryWords(ch)!, title: ch.name, detail: 'Sign in again in Channels so services and posts keep going out.', onClick: () => go('channels') })
  }
  const feeds = sb.data?.feeds.filter((f) => f.waiting).length ?? 0
  if (feeds) needs.push({ key: 'feeds', tone: 'warn', icon: 'video', label: 'Choose a date', title: `${feeds} new recording${feeds > 1 ? 's' : ''} waiting for a date`, detail: 'From the streambox. Each one becomes a service once it has a date.', onClick: () => go('services', { view: 'upcoming' }) })
  for (const m of sb.data?.missed ?? []) needs.push({ key: `m${m.empty.id}`, tone: 'warn', icon: 'video', label: 'No feed arrived', title: m.slot.series, detail: 'Pick what airs that week, or skip it.', onClick: () => go('streambox') })

  const sent = entries.flatMap((e) => e.deliveries.filter((d) => d.status === 'sent' && d.sent_at).map((d) => ({ e, d })))
    .sort((a, b) => +new Date(b.d.sent_at!) - +new Date(a.d.sent_at!)).slice(0, 5)

  return (
    <>
      <header className="page-head">
        <div className="page-head-text">
          <p className="eyebrow">{dateLong(new Date(now).toISOString(), tz)}</p>
          <h1 className="h-page"><TitleHelp text={`${greeting}, ${first}`} topic="home" /></h1>
        </div>
        {can(me, 'schedule.edit') && <button className="btn primary schedule-btn" aria-label="Schedule a service" onClick={() => go('services', { schedule: true })}><Icon name="plus" size={18} /><span>Schedule<span className="wide-only"> a service</span></span></button>}
      </header>

      <OnAirBar />

      <GetStarted />

      {!ready ? <Skeleton rows={1} height={190} /> : next && cd ? (
        <section className="horizon" aria-label="Next up">
          <div className="dawn">
            <div className="sunrise-heading">
              <p className="overline"><Icon name={next.live ? 'channels' : 'send'} size={17} />{next.live ? 'Next service' : 'Next post'}</p>
              <span className="until num" role="timer" aria-label={cd.past ? 'Due now' : `In ${cd.days} days ${cd.hours} hours ${cd.minutes} minutes`}>
                <Icon name="clock" size={14} />{cd.past ? 'Due now' : `In ${cd.days ? cd.days + 'd ' : ''}${cd.hours}h ${cd.minutes}m`}
              </span>
            </div>
            <h2>{title(next)}</h2>
            <p className="service-time">{dateLong(next.scheduled_at, tz)} <span>·</span> {timeOf(next.scheduled_at, tz)}</p>
            <div className="cluster">
              {next.live && nextContent ? <button className="btn sunrise-action" onClick={() => openService(nextContent.id)}>Open service<Icon name="arrow" size={17} /></button>
                : <button className="btn sunrise-action" onClick={() => go('services', { entry: next.id })}>Open details<Icon name="arrow" size={17} /></button>}
              {next.live && <button className="btn alt-action" onClick={() => setPlanB(next.id)}><Icon name="shield" size={16} />Plan B</button>}
            </div>
          </div>
          {next.live && nextContent && <div className="readout">
            <button className="read-link" onClick={() => openService(nextContent.id)}><Pill tone={blockers.length ? 'warn' : 'ok'}>{blockers.length ? 'Needs attention' : 'Ready to air'}</Pill>
              <span>Revision {next.rev} scheduled</span></button>
            <ul>{ready2.checks.filter(c => ['video', 'channels', 'logins', 'approved'].includes(c.key)).map(c =>
              <li key={c.key} className={c.ok ? 'done' : 'todo'}><Icon name={c.ok ? 'check' : 'alert'} size={15} />{c.short}</li>)}</ul>
          </div>}
        </section>
      ) : (
        can(me, 'schedule.edit') ? <NextDate empty /> : <Idle />

      )}

      {ready && next && !next.live && can(me, 'schedule.edit') && <NextDate />}
      <TeamWork />
      {can(me,'brand.write') && <LearningReminder />}
      <div className="work-grid">
      <div>
      <Section title="Needs you" count={needs.length || undefined}>
        {!ready ? <Skeleton rows={2} /> : needs.length === 0 ? (
          <Empty icon="check" title="You're all caught up">Nothing is waiting on you. New approvals and problems show up here.</Empty>
        ) : (
          <div className="list">
            {needs.slice(0, more ? undefined : 3).map((n) => (
              <div key={n.key} className="row split-row">
                <button className="row" onClick={n.onClick}>
                  <Glyph name={n.icon} tone={n.tone} />
                  <span className="row-main">
                    <span className="row-kicker">{n.label}</span>
                    <span className="row-title">{n.title}</span>
                    {n.detail && <span className="muted need-detail">{n.detail}</span>}
                  </span>
                  {!n.dismiss && <span className="chev"><Icon name="chevron" size={20} /></span>}
                </button>
                {n.dismiss && <button className="btn sm quiet" onClick={n.dismiss}>Dismiss</button>}
              </div>
            ))}
          </div>
        )}
      </Section>
      {needs.length > 3 && <button className="link-btn more-link" onClick={() => setMore(!more)}>{more ? 'Show less' : `View all ${needs.length} tasks`} <Icon name="chevron" size={15} /></button>}
      {ready2.builder}
      {!can(me, 'content.approve') && content.some(c => !c.archived_at && !c.revisions.at(-1)?.approved) && <Section title="Waiting for an Admin">
        <div className="list">{content.filter(c => !c.archived_at && !c.revisions.at(-1)?.approved).slice(0, 4).map(c =>
          <button key={c.id} className="row" onClick={() => c.kind === 'broadcast' ? openService(c.id) : go('content', { content: c.id })}>
            <Glyph name="clock" /><span className="row-main"><span className="row-title">{c.title}</span><span className="muted">Revision {c.latest_rev} · Awaiting approval</span></span><Icon name="chevron" />
          </button>)}</div>
      </Section>}
      </div><div>

      {ready && (
        <Section title="This week" count={week.length}>
          {!week.length && <Empty title="A clear week" icon="calendar">Scheduled services and posts for the next seven days appear here.</Empty>}
          <div className="list">
            {week.slice(0, 3).map((e) => (
              <button className="row" key={e.id} onClick={() => go('services', { entry: e.id })}>
                <span className="date-tile"><span>{new Date(e.scheduled_at).toLocaleString('en-US', { timeZone: tz, weekday: 'short' })}</span><b>{new Date(e.scheduled_at).toLocaleString('en-US', { timeZone: tz, day: 'numeric' })}</b></span>
                <span className="row-main"><span className="row-title">{title(e)}</span><span className="faint">{timeOf(e.scheduled_at, tz)} · {e.destinations.length} channel{e.destinations.length === 1 ? '' : 's'}</span></span>
                {e.live ? <Pill tone="gold">Live</Pill> : <Pill>Post</Pill>}
              </button>
            ))}
          </div>
        </Section>
      )}

      <button className="link-btn more-link" onClick={() => go('calendar')}>View calendar <Icon name="arrow" size={16} /></button>
      </div></div>
      <div className="quick-actions">
        <button onClick={() => go('create')}><Icon name="spark" />Create from a service</button>
        <button onClick={() => go('practice')}><Icon name="shield" />Rehearse safely</button>
        <button onClick={() => go('live')}><Icon name="channels" />Control room</button>
      </div>
      {ready && <LastReach />}

      {ready && can(me, 'limits.read') && (
        <Section title="Health">
          <LimitsNote always />
        </Section>
      )}

      {ready && (
        <Section title="Recently sent">
          {sent.length === 0 ? <p className="muted">Receipts for everything that goes out appear here.</p> : (
            <div className="list">
              {sent.map(({ e, d }) => (
                <div className="row" key={`${e.id}-${d.channel_id}`}>
                  <Glyph name="send" tone="ok" />
                  <span className="row-main">
                    <span className="row-title">{title(e)}</span>
                    <span className="muted ctags">{tag(d.channel_id, 18)} · {dateShort(d.sent_at!, tz)}, {timeOf(d.sent_at!, tz)}</span>
                  </span>
                  {d.url ? <a className="btn sm quiet" href={d.url} target="_blank" rel="noreferrer">Open<Icon name="chevron" size={16} /></a> : <Pill tone="ok">Sent</Pill>}
                </div>
              ))}
            </div>
          )}
        </Section>
      )}
      <Suspense fallback={<Skeleton rows={1} />}>
        {planB !== null && <PlanBSheet entryId={planB} onClose={() => setPlanB(null)} />}
        {reviewing !== null && <ReviewSheet startId={reviewing} onClose={() => setReviewing(null)} />}
      </Suspense>
    </>
  )
}

const STEP_OPEN: Record<string, Open> = { schedule: { view: 'schedules' }, kit: { studio: 'brand' }, recording: { studio: 'files' } }
const STEP_ICON: Record<string, IconName> = { church: 'home', channels: 'channels', team: 'people', alerts: 'bell', schedule: 'calendar', recording: 'video', kit: 'brush', voice: 'spark', pictures: 'image' }

/** The church's first-week list: what is set up once, worked out from what exists. Steps the person can't do say who
 *  does them instead of offering a button that would be refused. Hidden per browser once someone says so. */
function GetStarted() {
  const { me, go, ready, channels, entries } = useStore()
  const key = `getstarted-hidden:${me.org.id}`
  const [hidden, setHidden] = useState(() => { try { return localStorage.getItem(key) === '1' } catch { return false } })
  const [showDone, setShowDone] = useState(false)
  const list = useLoad(() => api.getStarted())
  // reload when the shared working set changes, so a step ticks itself off after you come back
  const sig = `${channels.length}:${entries.length}`
  const [seen, setSeen] = useState(sig)
  if (sig !== seen) { setSeen(sig); void list.reload() }
  if (hidden || !ready || !list.data || list.data.done === list.data.total) return null
  const { steps, done, total } = list.data
  const mine = steps.filter((s) => !s.done && s.can)
  const theirs = steps.filter((s) => !s.done && !s.can)
  const finished = steps.filter((s) => s.done)
  const hide = () => { try { localStorage.setItem(key, '1') } catch { /* optional */ } setHidden(true) }
  return (
    <section className="card setup" aria-label="Get set up">
      <div className="setup-head">
        <div className="stack-s">
          <p className="eyebrow">Get set up</p>
          <h2 className="h-card">{done === 0 ? `Welcome to urPost, ${(me.name || me.email).split(/[\s@]/)[0]}` : `${total - done} ${total - done === 1 ? 'step' : 'steps'} left`}</h2>
          <p className="muted">Try a service before connecting a channel. Nothing will be sent.</p>
          <button className="btn sm primary" onClick={() => go('practice')}>Start a rehearsal</button>
        </div>
        <div className="setup-ring" role="img" aria-label={`${done} of ${total} done`} style={{ ['--p' as string]: `${(done / total) * 100}%` }}><span className="num">{done}/{total}</span></div>
      </div>
      {mine.length > 0 && (
        <ol className="setup-steps">
          {mine.map((st, i) => (
            <li key={st.key} className={i === 0 ? 'next' : ''}>
              <Glyph name={STEP_ICON[st.key] ?? 'check'} tone={i === 0 ? 'gold' : ''} />
              <span className="row-main"><span className="row-title">{st.title}</span><span className="faint">{st.detail}</span></span>
              <button className={i === 0 ? 'btn sm primary' : 'btn sm'} onClick={() => go(st.tab as Tab, STEP_OPEN[st.key])}>{st.action}</button>
            </li>
          ))}
        </ol>
      )}
      {theirs.length > 0 && (
        <div className="stack-s">
          <p className="eyebrow">{mine.length ? 'An Admin sets these up' : 'Waiting on an Admin'}</p>
          <ul className="setup-theirs">{theirs.map((st) => <li key={st.key}><Icon name={STEP_ICON[st.key] ?? 'check'} size={16} /><span><strong>{st.title}.</strong> {st.detail}</span></li>)}</ul>
        </div>
      )}
      {showDone && (
        <ul className="setup-done">{finished.map((st) => <li key={st.key}><Icon name="check" size={16} />{st.title}</li>)}</ul>
      )}
      <div className="setup-foot">
        {finished.length > 0 ? <button className="link-btn" aria-expanded={showDone} onClick={() => setShowDone(!showDone)}>{showDone ? 'Hide' : 'Show'} what's done ({finished.length})</button> : <span />}
        <button className="link-btn quiet" onClick={hide}>Hide this list</button>
      </div>
    </section>
  )
}

const num = (v: number | null | undefined) => (typeof v === 'number' ? v.toLocaleString('en-US') : '–')

/** Incomplete readings are descriptive only. Matched seven-day observations live on Insights. */
export function LastReach() {
  const { me, go } = useStore()
  const r = useLoad(() => api.reachLast().catch(() => ({ last: null })))
  const last = r.data?.last
  if (!last || !last.any) return null
  const t = last.totals
  return (
    <Section title="Reach of the last service">
      <button className="card reach-card" onClick={() => go('services', { entry: last.entry_id })}>
        <span className="spread"><span className="row-title clip">{last.title}</span><span className="faint">{last.ended_at ? dateShort(last.ended_at, me.org.timezone) : ''}</span></span>
        <span className="stats">
          <span><b>{num(t.peak_live)}</b><span>Sum of channel peaks</span></span>
          <span><b>{num(t.views)}</b><span>Views so far</span></span>
          <span><b>{num(t.likes)}</b><span>Likes</span></span>
          <span><b>{num(t.comments)}</b><span>Comments{t.prayer ? ` · ${t.prayer} prayer` : ''}</span></span>
        </span>
        <span className="faint">Totals can include the same person more than once. Channel peaks may occur at different times.</span>
      </button>
    </Section>
  )
}
