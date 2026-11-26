import { useState } from 'react'
import { aiOf, api, can, type Content, type PlanService } from '../api'
import { STAGE_LABEL, stageOf, useStore, type Stage } from '../store'
import { ChannelTag, Empty, Icon, Pill, Sheet, Skeleton, dateShort, timeOf, useDo, useLoad } from '../ui'

const COLUMNS: { key: string; title: string; stages: Stage[]; hint: string }[] = [
  { key: 'needs', title: 'To review', stages: ['needs', 'edited'], hint: 'An Admin approves each one before it can go out.' },
  { key: 'ready', title: 'Ready to schedule', stages: ['approved'], hint: 'Approved. Pick a day, or use the suggested time.' },
  { key: 'sched', title: 'Scheduled', stages: ['scheduled'], hint: 'Goes out by itself at its time.' },
  { key: 'sent', title: 'Sent', stages: ['sent'], hint: 'Receipts are kept for good.' },
]
const KIND: Record<string, string> = { video: 'Video title', clip: 'Clip', notes: 'Study notes', article: 'Study notes' }

/** What kind of post a draft is, in words. */
const kindOf = (c: Content) => {
  const part = c.plan?.purpose ?? aiOf(c.revisions[0])?.part
  return part ? KIND[part] ?? null : c.kind === 'broadcast' ? 'Live service' : null
}

/** Posts as a board: where each one is on its path, what it is, and the next tap. Nothing here approves for anyone:
 *  Approve is the Admin's own tap on the exact revision they see. */
export function Board({ onOpen, onMake }: { onOpen: (id: number) => void; onMake: () => void }) {
  const { me, content, entries, channels, refresh } = useStore()
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const live = content.filter((c) => !c.archived_at)
  const mayApprove = can(me, 'content.approve')
  const maySchedule = can(me, 'schedule.edit')
  if (live.length === 0) return (
    <Empty icon="content" title="No posts yet" action={can(me, 'jobs.create') ? <button className="btn primary" onClick={onMake}>Make posts from a service</button> : undefined}>
      After a service airs, urPost can write its posts in your brand voice. They wait here for an Admin.
    </Empty>
  )
  return (
    <div className="board">
      {COLUMNS.map((col) => {
        const cards = live.filter((c) => col.stages.includes(stageOf(c, entries)))
        return (
          <section className="board-col stack-s" key={col.key} aria-label={col.title}>
            <header><h3 className="h-card">{col.title} <span className="faint">{cards.length}</span></h3><span className="faint">{col.hint}</span></header>
            {cards.length === 0 && <p className="faint board-empty">Nothing here.</p>}
            {cards.map((c) => {
              const st = stageOf(c, entries)
              const last = c.revisions[c.revisions.length - 1]
              const kind = kindOf(c)
              const at = c.plan?.at && new Date(c.plan.at) > new Date() ? c.plan : null
              const when = entries.find((e) => e.content_id === c.id && e.status !== 'cancelled' && e.rev === last.rev)
              return (
                <article className="card-post stack-s" key={c.id}>
                  <button className="card-open" onClick={() => onOpen(c.id)}>
                    <span className="cluster">{kind && <Pill>{kind}</Pill>}{st === 'edited' && <Pill tone="warn">{STAGE_LABEL[st]}</Pill>}</span>
                    <span className="row-title">{c.title || `Post ${c.id}`}</span>
                    <span className="muted clip3">{last.body}</span>
                  </button>
                  {st !== 'sent' && !when && at && <span className="faint"><Icon name="clock" size={14} /> Suggested {dateShort(at.at!, tz)}, {timeOf(at.at!, tz)}</span>}
                  {when && <span className="faint"><Icon name="clock" size={14} /> {dateShort(when.scheduled_at, tz)}, {timeOf(when.scheduled_at, tz)}</span>}
                  {(when?.destinations ?? at?.channels ?? []).length > 0 && (
                    <span className="cluster">{(when?.destinations ?? at?.channels ?? []).map((id) => {
                      const ch = channels.find((x) => x.id === id)
                      return <ChannelTag key={id} provider={ch?.provider} name={ch?.name ?? `Channel ${id}`} />
                    })}</span>
                  )}
                  <span className="cluster">
                    {(st === 'needs' || st === 'edited') && mayApprove && (
                      <button className="btn sm primary" disabled={busy} onClick={() => void run(async () => { await api.approve(c.id, last.rev); await refresh() }, 'Approved')}>Approve</button>
                    )}
                    {st === 'approved' && maySchedule && at && at.channels.length > 0 && (
                      <button className="btn sm primary" disabled={busy} onClick={() => void run(async () => { await api.schedule({ content_id: c.id, rev: last.rev, scheduled_at: at.at!, destinations: at.channels }); await refresh() }, 'Scheduled')}>Use suggested time</button>
                    )}
                    <button className="btn sm" onClick={() => onOpen(c.id)}>{st === 'approved' ? 'Choose a time' : 'Open'}</button>
                  </span>
                </article>
              )
            })}
          </section>
        )
      })}
    </div>
  )
}

const STATE: Record<PlanService['state'], string> = { none: '', working: 'Writing now', done: 'Posts written', failed: 'Last try failed' }

/** "Make posts from this service": pick one that aired, and what to write if its schedule has no plan. */
export function MakePostsSheet({ onClose }: { onClose: () => void }) {
  const { me, refresh } = useStore()
  const list = useLoad(() => api.planServices())
  const { busy, run } = useDo()
  const [parts, setParts] = useState<string[]>(['clips', 'post'])
  const tz = me.org.timezone
  const toggle = (p: string) => setParts(parts.includes(p) ? parts.filter((x) => x !== p) : [...parts, p])
  return (
    <Sheet title="Make posts from a service" eyebrow="Posts" onClose={onClose}>
      <p className="muted">urPost writes a transcript if there isn't one, then drafts posts in your brand voice. Everything arrives as a draft for an Admin to approve.</p>
      <div className="stack-s"><span className="eyebrow">If the schedule has no plan, write</span>
        {[['video', 'A video title and description'], ['clips', 'Clip captions'], ['post', 'Study notes']].map(([k, l]) => (
          <label className="check" key={k}><input type="checkbox" checked={parts.includes(k)} onChange={() => toggle(k)} />{l}</label>
        ))}
      </div>
      {!list.data ? <Skeleton rows={2} /> : list.data.length === 0 ? <Empty icon="calendar" title="No finished service yet">A service that has aired in the last 60 days shows here.</Empty> : (
        <div className="list">
          {list.data.map((s) => (
            <div className="row" key={s.broadcast_id}>
              <span className="row-main">
                <span className="row-title">{s.title}</span>
                <span className="faint">{dateShort(s.ended_at, tz)} · {s.series ?? 'No schedule'}{s.plan_lines ? ` · plan of ${s.plan_lines}` : ''}</span>
              </span>
              {STATE[s.state] && <Pill tone={s.state === 'failed' ? 'bad' : ''}>{STATE[s.state]}</Pill>}
              <button className="btn sm" disabled={busy || s.state === 'working' || (!s.plan_lines && parts.length === 0)} onClick={async () => {
                if (await run(() => api.makePosts(s.broadcast_id, s.plan_lines ? [] : parts), 'Writing posts. They will appear in To review')) { await list.reload(); await refresh() }
              }}>{s.state === 'done' ? 'Write more' : 'Make posts'}</button>
            </div>
          ))}
        </div>
      )}
    </Sheet>
  )
}
