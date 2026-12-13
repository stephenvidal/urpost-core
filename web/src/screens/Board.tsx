import { useEffect, useRef, useState } from 'react'
import { aiOf, api, can, type Content, type PlanProgress, type PlanService } from '../api'
import { deliveryStage, deliverySummary, entriesByContent, entryFor, needsPerson, previousEntry, STAGE_LABEL, STAGE_TONE, stageOf, useStore, type Stage } from '../store'
import { ChannelTag, Empty, Icon, Pill, Sheet, Skeleton, dateShort, timeOf, useDo, useLoad } from '../ui'

import { ReviewSheet } from './Review'

const COLUMNS: { key: string; title: string; stages: Stage[]; hint: string }[] = [
  { key: 'outcome', title: 'Delivery checks', stages: ['held', 'verify', 'partial', 'failed'], hint: 'Check the channel receipts before sending again.' },
  { key: 'needs', title: 'To review', stages: ['needs', 'edited'], hint: 'An Admin approves each one before it can go out.' },
  { key: 'ready', title: 'Ready to schedule', stages: ['approved'], hint: 'Approved. Pick a day, or use the suggested time.' },
  { key: 'sched', title: 'Scheduled', stages: ['scheduled', 'publishing'], hint: 'Waiting for its time or sending now.' },
  { key: 'sent', title: 'Sent', stages: ['sent'], hint: 'Receipts are kept for good.' },
]
const KIND: Record<string, string> = { video: 'Video title', clip: 'Clip', notes: 'Study notes', article: 'Study notes', quote: 'Quote', reminder: 'Reminder' }

/** What kind of post a draft is, in words. */
const kindOf = (c: Content) => {
  const part = c.plan?.purpose ?? aiOf(c.revisions[0])?.part
  return part ? KIND[part] ?? null : c.kind === 'broadcast' ? 'Live service' : null
}

/** Posts as a board: where each one is on its path, what it is, and the next tap. Nothing here approves for anyone:
 *  Approve is the Admin's own tap on the exact revision they see. */
export function Board({ onOpen, onMake }: { onOpen: (id: number) => void; onMake: () => void }) {
  const { me, content, entries, channels, refresh, go } = useStore()
  const [more, setMore] = useState<Record<string, number>>({})
  const [search, setSearch] = useState('')
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const [review, setReview] = useState<number | null>(null)
  const live = content.filter((c) => !c.archived_at)
  const query = search.trim().toLowerCase()
  const grouped = entriesByContent(entries)
  const cards = live.filter((c) => !query || (c.title + ' ' + c.revisions[c.revisions.length - 1].body).toLowerCase().includes(query)).map((c) => {
    const mine = grouped.get(c.id) ?? []
    const when = entryFor(c, mine)
    const previous = previousEntry(c, mine)
    const receipt = (previous && needsPerson(previous, Date.now()) && (!when || !needsPerson(when, Date.now()))) ? previous : when ?? previous
    return { c, st: stageOf(c, mine), when, receipt }
  })
  const mayApprove = can(me, 'content.approve')
  const maySchedule = can(me, 'schedule.edit')
  if (live.length === 0) return (
    <Empty icon="content" title="No posts yet" action={can(me, 'jobs.create') ? <button className="btn primary" onClick={onMake}>Make posts from a service</button> : undefined}>
      After a service airs, urPost can write its posts in your brand voice. They wait here for an Admin.
    </Empty>
  )
  return (
    <div className="board">
      {(live.length > 12 || search) && <input className="input board-search" type="search" aria-label="Find a post" placeholder="Find by title or words" value={search}
        onChange={(e) => { setSearch(e.target.value); setMore({}) }} />}
      {review !== null && <ReviewSheet startId={review} onClose={() => setReview(null)} />}
      {COLUMNS.map((col) => {
        const group = cards.filter(({ st }) => col.stages.includes(st))
        const attention = col.key === 'outcome'
        if (attention && !group.length) return null
        if (attention) {
          const now = Date.now()
          const priority = (item: typeof cards[number]) => item.st === 'verify' ? 2 : item.receipt && needsPerson(item.receipt, now) ? 1 : 0
          group.sort((a, b) => priority(b) - priority(a))
        }
        if (col.key === 'sched') group.sort((a, b) => (a.when?.scheduled_at ?? '').localeCompare(b.when?.scheduled_at ?? ''))
        const limit = more[col.key] ?? 12
        return (
          <section className={`board-col stack-s${attention ? ' board-checks' : ''}`} key={col.key} aria-label={col.title}>
            <header><h3 className="h-card">{col.title} <span className="faint">{group.length}</span></h3><span className="faint">{col.hint}</span></header>
            {group.length === 0 && <p className="faint board-empty">{query ? 'No matches.' : 'Nothing here.'}</p>}
            {group.slice(0, limit).map(({ c, st, when, receipt }) => {
              const last = c.revisions[c.revisions.length - 1]
              const kind = kindOf(c)
              const at = c.plan?.at && new Date(c.plan.at) > new Date() ? c.plan : null
              const check = receipt && deliveryStage(receipt)
              return (
                <article className="card-post stack-s" key={c.id}>
                  <button className="card-open" onClick={() => onOpen(c.id)}>
                    <span className="cluster">{kind && <Pill>{kind}</Pill>}{(attention || st === 'edited' || st === 'publishing') && <Pill tone={STAGE_TONE[st]}>{STAGE_LABEL[st]}</Pill>}</span>
                    <span className="row-title">{c.title || `Post ${c.id}`}</span>
                    <span className="muted clip3">{last.body}</span>
                  </button>
                  {receipt && check && (deliverySummary(receipt) || receipt.rev !== last.rev) && (
                    <span className="faint">Revision {receipt.rev} · {receipt.rev !== last.rev && STAGE_LABEL[check] + ' · '}{deliverySummary(receipt) || dateShort(receipt.scheduled_at, tz)}</span>
                  )}
                  {st !== 'sent' && !when && at && <span className="faint"><Icon name="clock" size={14} /> Suggested {dateShort(at.at!, tz)}, {timeOf(at.at!, tz)}</span>}
                  {when && <span className="faint"><Icon name="clock" size={14} /> {dateShort(when.scheduled_at, tz)}, {timeOf(when.scheduled_at, tz)}</span>}
                  {(when?.destinations ?? at?.channels ?? []).length > 0 && (
                    <span className="cluster">{(when?.destinations ?? at?.channels ?? []).map((id) => {
                      const ch = channels.find((x) => x.id === id)
                      return <ChannelTag key={id} provider={ch?.provider} name={ch?.name ?? `Channel ${id}`} />
                    })}</span>
                  )}
                  <span className="cluster">
                    {receipt && (attention || receipt.rev !== last.rev || st === 'sent') &&
                      <button className={attention ? 'btn sm primary' : 'btn sm'} onClick={() => receipt.live
                        ? go('service', { content: c.id, svc: 'golive' }) : go('services', { entry: receipt.id })}>
                        {check === 'held' || check === 'scheduled' ? 'Open date' : check === 'verify' ? 'Check channels' : 'View receipt'}
                      </button>}
                    {(st === 'needs' || st === 'edited') && mayApprove && (
                      <button className="btn sm primary" disabled={busy} onClick={() => setReview(c.id)}>Review</button>
                    )}
                    {st === 'approved' && maySchedule && at && at.channels.length > 0 && (
                      <button className="btn sm primary" disabled={busy} onClick={() => void run(async () => { await api.schedule({ content_id: c.id, rev: last.rev, scheduled_at: at.at!, destinations: at.channels }); await refresh() }, 'Scheduled')}>Use suggested time</button>
                    )}
                    <button className="btn sm" onClick={() => onOpen(c.id)}>{st === 'approved' ? 'Choose a time' : attention ? (c.kind === 'post' ? 'View post' : 'View service') : 'Open'}</button>
                  </span>
                </article>
              )
            })}
            {group.length > limit && <button className="btn" onClick={() => setMore((v) => ({ ...v, [col.key]: limit + 12 }))}>Show more ({group.length - limit})</button>}
          </section>
        )
      })}
    </div>
  )
}

const STATE: Record<PlanService['state'], string> = { none: '', working: 'Writing now', done: 'Posts written', failed: 'Stopped' }

/** How many of each kind were made, in words: "1 video title, 2 clips". */
const tally = (made: NonNullable<PlanProgress['made']>) => {
  const n: Record<string, number> = {}
  for (const m of made) n[m.kind] = (n[m.kind] ?? 0) + 1
  return Object.entries(n).map(([k, c]) => `${c} ${k}${c > 1 && !k.endsWith('notes') ? 's' : ''}`).join(', ')
}

/** Where one service's posts are: the step, a real progress bar while an add-on works, why it waits, why it stopped,
 *  and what it made (each draft opens). Shown in the sheet and above the board. */
export function PlanProgressView({ p, onOpen }: { p: PlanProgress; onOpen?: (id: number) => void }) {
  if (p.state === 'none') return null
  const pct = Math.round((p.progress ?? 0) * 100)
  const stepNo = p.step === 'drafts' ? p.steps ?? 1 : 1
  const stepName = p.step === 'transcript' ? 'Transcript' : 'Writing the posts'
  if (p.state === 'working') return (
    <div className="stack-s plan-progress" data-testid="plan-progress">
      <span className="faint">Step {stepNo} of {p.steps ?? 2} · {stepName}</span>
      {p.phase === 'running' ? (
        <>
          <div className="meter" role="progressbar" aria-label={stepName} aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${Math.max(3, pct)}%` }} /></div>
          <span className="muted">{p.stage}{pct > 0 ? ` · ${pct}%` : ''}{p.worker ? ` · on ${p.worker}` : ''}</span>
        </>
      ) : <span className="muted"><Icon name="clock" size={14} /> {p.why}</span>}
      {p.error && <span className="faint">The last try stopped: {p.error}{p.attempts && p.max_attempts ? ` (try ${p.attempts} of ${p.max_attempts})` : ''}</span>}
    </div>
  )
  if (p.state === 'failed') return (
    <div className="stack-s plan-progress" data-testid="plan-progress">
      <span className="muted"><Icon name="alert" size={14} /> {p.step === 'transcript' ? 'The transcript step stopped' : 'Writing the posts stopped'}: {p.error}</span>
    </div>
  )
  const made = (p.made ?? []).filter((m) => !m.archived)
  return (
    <div className="stack-s plan-progress" data-testid="plan-progress">
      <span className="muted"><Icon name="check" size={14} /> {made.length ? `Wrote ${made.length} draft${made.length > 1 ? 's' : ''}: ${tally(made)}. They wait in To review.` : 'Finished, but no draft came back.'}</span>
      {made.length > 0 && onOpen && (
        <span className="cluster" style={{ flexWrap: 'wrap' }}>
          {made.map((m) => <button key={m.id} className="btn sm" onClick={() => onOpen(m.id)}>{m.title || `Post ${m.id}`}</button>)}
        </span>
      )}
      {(p.notes ?? []).map((n) => <span key={n} className="faint">{n}</span>)}
    </div>
  )
}

const PLANS_CHANGED = 'urpost:plans'

/** Keeps a list of services fresh: every few seconds while anything is being written, else every half minute. */
function usePlanServices(onDone?: () => void) {
  const list = useLoad(() => api.planServices())
  const working = (list.data ?? []).some((s) => s.state === 'working')
  const was = useRef(working)
  useEffect(() => {  // a run started elsewhere on the page (the sheet) wakes every list at once
    const wake = () => void list.reload()
    window.addEventListener(PLANS_CHANGED, wake)
    return () => window.removeEventListener(PLANS_CHANGED, wake)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (was.current && !working) onDone?.()  // new drafts arrived: the board picks them up now, not in 20 s
    was.current = working
    const t = window.setInterval(() => void list.reload(), working ? 4000 : 30_000)
    return () => window.clearInterval(t)
  }, [working]) // eslint-disable-line react-hooks/exhaustive-deps
  return list
}

/** Above the board: posts being written right now, and ones that just finished, so progress is never out of sight. */
export function WritingNow({ onOpen }: { onOpen: (id: number) => void }) {
  const { refresh } = useStore()
  const list = usePlanServices(() => void refresh())
  const recent = Date.now() - 3 * 3600_000
  const shown = (list.data ?? []).filter((s) => s.state === 'working' || ((s.state === 'done' || s.state === 'failed') && +new Date(s.updated_at ?? 0) > recent))
  if (!shown.length) return null
  return (
    <section className="card pad stack-s" aria-label="Posts being written" data-testid="writing-now">
      <h3 className="h-card">{shown.some((s) => s.state === 'working') ? 'Writing posts now' : 'Posts just written'}</h3>
      {shown.map((s) => (
        <div className="stack-s" key={s.broadcast_id}>
          <span className="spread"><span className="row-title">{s.title}</span>{STATE[s.state] && <Pill tone={s.state === 'failed' ? 'bad' : s.state === 'done' ? 'ok' : 'gold'}>{STATE[s.state]}</Pill>}</span>
          <PlanProgressView p={s} onOpen={onOpen} />
        </div>
      ))}
    </section>
  )
}

/** "Make posts from this service": pick one that aired, and what to write if its schedule has no plan. */
export function MakePostsSheet({ onClose, onOpen, focus }: { onClose: () => void; onOpen?: (id: number) => void; focus?: number }) {
  const { me, refresh } = useStore()
  const list = usePlanServices(() => void refresh())
  const { busy, run } = useDo()
  const [parts, setParts] = useState<string[]>(['clips', 'quotes', 'post'])
  const tz = me.org.timezone
  const toggle = (p: string) => setParts(parts.includes(p) ? parts.filter((x) => x !== p) : [...parts, p])
  const rows = [...(list.data ?? [])].sort((a, b) => (a.broadcast_id === focus ? -1 : b.broadcast_id === focus ? 1 : 0))
  return (
    <Sheet title="Make posts from a service" eyebrow="Posts" onClose={onClose}>
      <p className="muted">urPost writes a transcript if there isn't one, then drafts posts in your brand voice. Everything arrives as a draft for an Admin to approve. You can close this: progress also shows above the board.</p>
      <div className="stack-s"><span className="eyebrow">If the schedule has no plan, write</span>
        {[['video', 'A video title and description'], ['clips', 'Clip captions'], ['quotes', 'Quote posts, each with a picture'], ['reminder', 'A midweek reminder for the next service'], ['post', 'Study notes']].map(([k, l]) => (
          <label className="check" key={k}><input type="checkbox" checked={parts.includes(k)} onChange={() => toggle(k)} />{l}</label>
        ))}
      </div>
      {list.error && <p className="muted">{list.error}</p>}
      {!list.data ? <Skeleton rows={2} /> : rows.length === 0 ? <Empty icon="calendar" title="No finished service yet">A service that has aired in the last 60 days shows here.</Empty> : (
        <div className="list">
          {rows.map((s) => (
            <div className="row stack-s" key={s.broadcast_id} style={{ display: 'flex', flexDirection: 'column', alignItems: 'stretch' }}>
              <span className="spread" style={{ alignItems: 'flex-start', gap: 12 }}>
                <span className="row-main">
                  <span className="row-title">{s.title}</span>
                  <span className="faint">{dateShort(s.ended_at, tz)} · {s.series ?? 'No schedule'}{s.plan_lines ? ` · plan of ${s.plan_lines}` : ''}</span>
                </span>
                {STATE[s.state] && <Pill tone={s.state === 'failed' ? 'bad' : s.state === 'done' ? 'ok' : 'gold'}>{STATE[s.state]}</Pill>}
              </span>
              <PlanProgressView p={s} onOpen={onOpen ? (id) => { onClose(); onOpen(id) } : undefined} />
              <span className="cluster">
                <button className="btn sm" disabled={busy || s.state === 'working' || (!s.plan_lines && parts.length === 0)} onClick={async () => {
                  if (await run(() => api.makePosts(s.broadcast_id, s.plan_lines ? [] : parts), 'Started. Progress shows here and above the board')) { window.dispatchEvent(new Event(PLANS_CHANGED)); await refresh() }
                }}>{s.state === 'done' ? 'Write more' : s.state === 'failed' ? 'Try again' : 'Make posts'}</button>
              </span>
            </div>
          ))}
        </div>
      )}
    </Sheet>
  )
}
