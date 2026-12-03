import { useState } from 'react'
import { api, can, expiringSoon, expiryWords, type Content, type Entry } from '../api'
import { OnAirBar } from './LiveRoom'
import { PlanBSheet } from './PlanB'
import { ReviewSheet } from './Review'
import { StreamboxCard } from './Streambox'
import { LimitsNote } from './Limits'
import { ThumbnailStudio, thumbnailBuilderAvailable } from './CoverPanel'
import { needsPerson, useStore, type Open, type Tab } from '../store'
import { TitleHelp, ChannelTag, countdown, dateLong, dateShort, Empty, Glyph, Icon, Pill, Section, Skeleton, timeOf, useDo, useLoad, useNow, type IconName, type Tone } from '../ui'

type Need = { dismiss?: () => void; key: string; tone: Tone; icon: IconName; label: string; title: string; detail: string; onClick: () => void }

export function TodayScreen() {
  const { me, content, entries, channels, ready, go, refresh } = useStore()
  const dismiss = async (id: number) => { try { await api.acknowledgeEntry(id); await refresh() } catch { /* the sheet explains why when it can't */ } }
  const [reviewing, setReviewing] = useState<number | null>(null)
  const [planB, setPlanB] = useState<number | null>(null)
  const now = useNow()
  const tz = me.org.timezone
  const title = (id: number) => content.find((c) => c.id === id)?.title || `Content ${id}`
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const tag = (id: number, size = 20) => <ChannelTag provider={channels.find((c) => c.id === id)?.provider} name={channelName(id)} size={size} />

  const hour = Number(new Date(now).toLocaleString('en-US', { timeZone: tz, hour: 'numeric', hourCycle: 'h23' }))
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  const first = (me.name || me.email).split(/[\s@]/)[0]

  const upcoming = entries.filter((e) => e.status === 'scheduled').sort((a, b) => +new Date(a.scheduled_at) - +new Date(b.scheduled_at))
  const next = upcoming.find((e) => e.live) ?? upcoming[0]
  const week = upcoming.filter((e) => +new Date(e.scheduled_at) - now < 7 * 86_400_000)
  const cd = next ? countdown(+new Date(next.scheduled_at), now) : null

  const needs: Need[] = []
  if (can(me, 'content.approve')) {
    for (const c of content.filter((x) => !x.archived_at)) {
      const last = c.revisions[c.revisions.length - 1]
      if (!last.approved) needs.push({ key: `a${c.id}`, tone: 'warn', icon: 'check', label: c.latest_approved_rev ? 'Edited, approve again' : 'Approve', title: c.title || `Content ${c.id}`, detail: last.body.slice(0, 90), onClick: () => setReviewing(c.id) })
    }
  }
  for (const e of entries) {
    const unknown = e.deliveries.filter((d) => d.status === 'unknown')
    if (unknown.length) needs.push({ key: `u${e.id}`, tone: 'bad', icon: 'alert', label: 'Check the channel', title: title(e.content_id), detail: `Unsure if it posted to ${unknown.map((d) => channelName(d.channel_id)).join(', ')}.`, onClick: () => go('services', { entry: e.id }) })
    else if (e.status === 'held') needs.push({ key: `h${e.id}`, tone: 'warn', icon: 'clock', label: 'Held, pick a new time', title: title(e.content_id), detail: e.note ?? '', onClick: () => go('services', { entry: e.id }) })
    else if ((e.status === 'failed' || e.status === 'partial') && needsPerson(e, now)) needs.push({ dismiss: can(me, 'schedule.edit') ? () => void dismiss(e.id) : undefined, key: `f${e.id}`, tone: 'bad', icon: 'alert', label: e.status === 'partial' ? 'Partly sent' : 'Did not send', title: title(e.content_id), detail: e.note ?? '', onClick: () => go('services', { entry: e.id }) })
  }
  if (can(me, 'channels.manage')) {
    for (const ch of channels) if (ch.status === 'error') needs.push({ key: `c${ch.id}`, tone: 'bad', icon: 'channels', label: 'Login needs attention', title: ch.name, detail: ch.last_error ?? '', onClick: () => go('channels') })
    else if (ch.status === 'connected' && expiringSoon(ch)) needs.push({ key: `x${ch.id}`, tone: 'warn', icon: 'clock', label: expiryWords(ch)!, title: ch.name, detail: 'Sign in again in Channels so services and posts keep going out.', onClick: () => go('channels') })
  }

  const sent = entries.flatMap((e) => e.deliveries.filter((d) => d.status === 'sent' && d.sent_at).map((d) => ({ e, d })))
    .sort((a, b) => +new Date(b.d.sent_at!) - +new Date(a.d.sent_at!)).slice(0, 5)

  return (
    <>
      <header className="page-head">
        <div className="page-head-text">
          <p className="eyebrow">{dateLong(new Date(now).toISOString(), tz)}</p>
          <h1 className="h-page"><TitleHelp text={`${greeting}, ${first}`} topic="home" /></h1>
        </div>
      </header>

      <OnAirBar />

      <GetStarted />

      {ready && <LimitsNote />}

      {!ready ? <Skeleton rows={1} height={190} /> : next && cd ? (
        <section className="hero" aria-label="Next up">
          <p className="eyebrow"><Icon name="clock" size={15} />{cd.past ? 'Sending now' : 'Next up'}</p>
          <h2>{title(next.content_id)}</h2>
          <div className="countdown" role="timer" aria-label={`In ${cd.days} days ${cd.hours} hours ${cd.minutes} minutes`}>
            {cd.past ? <div className="unit"><b>Due</b></div> : <>
              {cd.days > 0 && <div className="unit"><b>{cd.days}</b><i>{cd.days === 1 ? 'day' : 'days'}</i></div>}
              <div className="unit"><b>{cd.hours}</b><i>hr</i></div>
              <div className="unit"><b>{String(cd.minutes).padStart(2, '0')}</b><i>min</i></div>
            </>}
          </div>
          <p className="when">{dateLong(next.scheduled_at, tz)} at {timeOf(next.scheduled_at, tz)}</p>
          <div className="dests">{next.destinations.map((id) => <span className="chip" key={id}>{tag(id, 18)}</span>)}</div>
          {next.live && <div><button className="btn sm quiet" style={{ color: '#e7c77d' }} onClick={() => setPlanB(next.id)}>Plan B: if urPost can't go live</button></div>}
        </section>
      ) : (
        <section className="hero idle" aria-label="Next up">
          <p className="eyebrow">Next up</p>
          <h2>Nothing is scheduled</h2>
          <p className="when">Approved content you schedule will count down here.</p>
          {can(me, 'schedule.edit') && <div><button className="btn primary" onClick={() => go('services', { schedule: true })}><Icon name="plus" size={18} />Schedule a service</button></div>}
        </section>
      )}

      {ready && <StreamboxCard />}

      {ready && next && <Readiness entry={next} content={content.find((c) => c.id === next.content_id)} onReview={setReviewing} />}

      {ready && week.length > 0 && (
        <Section title="This week" count={week.length}>
          <div className="list">
            {week.map((e) => (
              <button className="row" key={e.id} onClick={() => go('services', { entry: e.id })}>
                <span className="time">{dateShort(e.scheduled_at, tz)}<br />{timeOf(e.scheduled_at, tz)}</span>
                <span className="row-main"><span className="row-title">{title(e.content_id)}</span><span className="faint ctags">{e.destinations.map((id) => tag(id, 18))}</span></span>
                {e.live ? <Pill tone="gold">Live</Pill> : <Pill>Post</Pill>}
              </button>
            ))}
          </div>
        </Section>
      )}

      {ready && <LastReach />}

      <Section title="Needs you" count={needs.length || undefined}>
        {!ready ? <Skeleton rows={2} /> : needs.length === 0 ? (
          <Empty icon="check" title="You're all caught up">Nothing is waiting on you. New approvals and problems show up here.</Empty>
        ) : (
          <div className="list">
            {needs.map((n) => (
              <div key={n.key} className="row" style={{ padding: 0 }}>
              <button className="row" style={{ flex: 1, width: 'auto', minWidth: 0 }} onClick={n.onClick}>
                <Glyph name={n.icon} tone={n.tone} />
                <span className="row-main">
                  <span className="faint" style={{ fontWeight: 650 }}>{n.label}</span>
                  <span className="row-title">{n.title}</span>
                  {n.detail && <span className="muted clip">{n.detail}</span>}
                </span>
                {!n.dismiss && <span className="chev"><Icon name="chevron" size={20} /></span>}
              </button>
              {n.dismiss && <button className="btn sm quiet" style={{ flex: 'none', marginRight: 12 }} onClick={n.dismiss}>Dismiss</button>}
              </div>
            ))}
          </div>
        )}
      </Section>

      {ready && (
        <Section title="Recently sent">
          {sent.length === 0 ? <p className="muted">Receipts for everything that goes out appear here.</p> : (
            <div className="list">
              {sent.map(({ e, d }) => (
                <div className="row" key={`${e.id}-${d.channel_id}`}>
                  <Glyph name="send" tone="ok" />
                  <span className="row-main">
                    <span className="row-title">{title(e.content_id)}</span>
                    <span className="muted ctags">{tag(d.channel_id, 18)} · {dateShort(d.sent_at!, tz)}, {timeOf(d.sent_at!, tz)}</span>
                  </span>
                  {d.url ? <a className="btn sm quiet" href={d.url} target="_blank" rel="noreferrer">Open<Icon name="chevron" size={16} /></a> : <Pill tone="ok">Sent</Pill>}
                </div>
              ))}
            </div>
          )}
        </Section>
      )}
      {planB !== null && <PlanBSheet entryId={planB} onClose={() => setPlanB(null)} />}
      {reviewing !== null && <ReviewSheet startId={reviewing} onClose={() => setReviewing(null)} />}
    </>
  )
}

type Fix = { label: string; primary?: boolean; run: () => void | Promise<void> }
type Check = { key: string; label: string; ok: boolean; detail?: string; fixes: Fix[]; waiting?: string }

/** Is the next service ready to air? Each line is true or false from what the server holds; missing ones are listed, not
 *  hidden, and each has the one-tap fix for it right there (a person still approves: nothing here approves by itself). */
function Readiness({ entry, content, onReview }: { entry: Entry; content?: Content; onReview: (id: number) => void }) {
  const { me, go, channels, content: all, refresh } = useStore()
  const [building, setBuilding] = useState(false)
  const { busy, run } = useDo()
  // The newest revision is what will air once approved (approving moves the calendar entry to it), so it is the one checked.
  const last = content?.revisions[content.revisions.length - 1]
  const rev = last
  const open = () => content && go('content', { content: content.id })
  const mayWrite = can(me, 'content.write') && !!content && !content.archived_at
  const before = content ? lastThumbnail(content, all) : null
  const setThumb = (id: number) => run(async () => { await api.setCovers(content!.id, { expected_rev: last!.rev, upcoming_mode: 'custom', upcoming_thumbnail_id: id }); await refresh() }, 'Thumbnail chosen. It needs approving with the rest.')
  const dests = entry.destinations.map((id) => channels.find((c) => c.id === id)).filter((c): c is NonNullable<typeof c> => !!c)
  // A login that ends before the service starts is as good as broken for it.
  const endsFirst = (c: (typeof dests)[number]) => !!c.login_expires_at && +new Date(c.login_expires_at) <= +new Date(entry.scheduled_at)
  const broken = dests.filter((c) => c.status !== 'connected' || endsFirst(c))
  const checks: Check[] = [
    { key: 'video', label: 'Video in the library', ok: !!(rev?.media_id ?? content?.media_id), fixes: mayWrite ? [{ label: 'Choose a video', primary: true, run: open }] : [] },
    { key: 'words', label: 'Title and description', ok: !!content?.title && !!rev?.body.trim(), fixes: mayWrite ? [{ label: 'Write them', primary: true, run: open }] : [] },
    { key: 'thumb', label: 'Thumbnail chosen', ok: !!rev?.thumbnail_id, fixes: mayWrite ? [
      ...(thumbnailBuilderAvailable && can(me, 'library.write') ? [{ label: 'Auto-design', primary: true, run: () => setBuilding(true) }] : []),
      ...(before ? [{ label: `Use ${before.label}`, run: () => setThumb(before.id) }] : []),
    ] : [] },
    { key: 'channels', label: 'Channels picked', ok: dests.length > 0, fixes: can(me, 'schedule.edit') ? [{ label: 'Pick channels', primary: true, run: () => go('services', { entry: entry.id }) }] : [] },
    { key: 'logins', label: 'Channel logins working', ok: dests.length > 0 && broken.length === 0, detail: broken.length ? broken.map((c) => `${c.name}: ${c.status === 'error' ? 'login stopped working' : c.status === 'connected' ? 'login expires before the service' : 'not checked yet'}`).join(' · ') : undefined,
      fixes: dests.length && can(me, 'channels.manage') ? [{ label: broken.some((c) => c.status === 'error' || endsFirst(c)) ? 'Reconnect' : 'Check login', primary: true, run: () => go('channels') }] : [] },
    { key: 'approved', label: 'Approved by an Admin', ok: !!rev?.approved, detail: !rev?.approved && content?.latest_approved_rev ? 'An earlier version was approved; the newest edit needs approving again.' : undefined,
      fixes: content && can(me, 'content.approve') ? [{ label: 'Review and approve', primary: true, run: () => onReview(content.id) }] : [], waiting: can(me, 'content.approve') ? undefined : 'Waiting on an Admin' },
  ]
  const missing = checks.filter((c) => !c.ok)
  return (
    <Section title={missing.length ? `Ready to air: ${checks.length - missing.length} of ${checks.length}` : 'Ready to air'}>
      <div className="list">
        {checks.map((c) => (
          <div className={`row ready-row${c.ok ? '' : ' todo'}`} key={c.key}>
            <Glyph name={c.ok ? 'check' : 'alert'} tone={c.ok ? 'ok' : 'warn'} />
            <span className="row-main"><span className="row-title">{c.label}</span>{!c.ok && c.detail && <span className="faint">{c.detail}</span>}</span>
            {!c.ok && (c.fixes.length > 0 ? (
              <span className="ready-fixes">{c.fixes.map((f) => <button key={f.label} className={`btn sm${f.primary ? ' primary' : ''}`} disabled={busy} onClick={() => void f.run()}>{f.label}</button>)}</span>
            ) : c.waiting ? <Pill>{c.waiting}</Pill> : null)}
          </div>
        ))}
      </div>
      {building && content && last && <ThumbnailStudio title={content.title} seriesId={content.series_id} contentId={content.id} mediaId={last.media_id ?? content.media_id}
        onClose={() => setBuilding(false)} onAttach={async (id) => { await setThumb(id); setBuilding(false) }} />}
    </Section>
  )
}

/** The thumbnail the newest other service used (same schedule first), to reuse with one tap. */
export function lastThumbnail(c: Content, all: Content[]): { id: number; label: string } | null {
  const used = all.filter((x) => x.id !== c.id && x.kind === 'broadcast').map((x) => {
    const r = [...x.revisions].reverse().find((v) => v.approved && v.thumbnail_id)
    return r ? { x, id: r.thumbnail_id!, at: r.created_at } : null
  }).filter((v): v is NonNullable<typeof v> => !!v)
  const pick = (list: typeof used) => list.sort((a, b) => b.at.localeCompare(a.at))[0]
  const same = c.series_id ? pick(used.filter((v) => v.x.series_id === c.series_id)) : undefined
  const any = same ?? pick(used)
  if (!any) return null
  return { id: any.id, label: same ? "last week's" : 'the last one' }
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
          <p className="muted">Do these once and your services run themselves. Each one ticks off on its own.</p>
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
const change = (p: number | null | undefined) => (typeof p === 'number' ? <em className={`chg ${p >= 0 ? 'up' : 'down'}`}>{p >= 0 ? '▲' : '▼'} {Math.abs(p)}%</em> : null)

/** How many people the last service reached, from YouTube and Facebook, compared with the one before. Read-only. */
function LastReach() {
  const { me, go } = useStore()
  const r = useLoad(() => api.reachLast().catch(() => ({ last: null })))
  const last = r.data?.last
  if (!last || !last.any) return null
  const ch = r.data && 'change' in r.data ? r.data.change : null
  const t = last.totals
  return (
    <Section title="Reach of the last service">
      <button className="card reach-card" onClick={() => go('services', { entry: last.entry_id })}>
        <span className="spread"><span className="row-title clip">{last.title}</span><span className="faint">{last.ended_at ? dateShort(last.ended_at, me.org.timezone) : ''}</span></span>
        <span className="stats">
          <span><b>{num(t.peak_live)}</b><span>Most at once {change(ch?.peak_live)}</span></span>
          <span><b>{num(t.views)}</b><span>Views so far {change(ch?.views)}</span></span>
          <span><b>{num(t.likes)}</b><span>Likes</span></span>
          <span><b>{num(t.comments)}</b><span>Comments{t.prayer ? ` · ${t.prayer} prayer` : ''}</span></span>
        </span>
        <span className="faint">{ch ? `Compared with “${ch.title}”. ` : ''}From YouTube and Facebook; replay views keep coming for a week.</span>
      </button>
    </Section>
  )
}
