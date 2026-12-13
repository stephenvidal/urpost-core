import { useEffect, useState } from 'react'
import { call, can, roleLabel, type Content, type Slot } from '../api'
import { useStore } from '../store'
import { dateShort, Field, Glyph, Icon, isoToZoned, Notice, Pill, Section, Sheet, timeOf, useDo, useLoad, zonedToIso } from '../ui'

type Request = {
  id: number; content_id: number | null; slot_id: number | null; slot_at: string | null; rev: number | null; title: string; task: string
  assigned_to: string; requested_by: string; due_at: string; status: string; mine: boolean; requester: boolean; stale: boolean
  messages: { text: string; kind: string; name: string; at: string; second: number | null }[]
}
type Target = { content: Content; slot?: never } | { slot: Slot; content?: never }
type Roster = { people: { id: number; role: string; name: string }[]; me: number }
const url = '/api/team-work'
const words: Record<string, string> = { open: 'Open', comment: 'Comment', request: 'Request', changes: 'Changes requested', remind: 'Reminder', done: 'Complete', closed: 'Closed', close: 'Closed' }
const clock = (second: number) => Math.floor(second / 60) + ':' + String(Math.floor(second % 60)).padStart(2, '0')
const version = (r: Request, tz: string) => r.slot_at ? dateShort(r.slot_at, tz) : 'Revision ' + r.rev
const due = (r: Request, tz: string) => (+new Date(r.due_at) < Date.now() ? 'Overdue' : 'Due') + ' ' + dateShort(r.due_at, tz) + ', ' + timeOf(r.due_at, tz)
const active = (r: Request) => ['open', 'changes'].includes(r.status)

export function AssignmentButton({ target, compact = false }: { target: Target; compact?: boolean }) {
  const { me } = useStore()
  const [open, setOpen] = useState(false)
  if (!can(me, target.slot ? 'schedule.edit' : 'content.write')) return null
  return <>
    <button className="btn sm" type="button" onClick={() => setOpen(true)}><Icon name="people" size={17} />{compact ? 'Assign' : 'Request feedback'}</button>
    {open && <Sheet title={target.slot ? 'Assign this date' : 'Request feedback'} eyebrow="Team" onClose={() => setOpen(false)}>
      <Assign target={target} close={() => setOpen(false)} />
    </Sheet>}
  </>
}

function Assign({ target, close }: { target: Target; close: () => void }) {
  const { me } = useStore()
  const tz = me.org.timezone
  const roster = useLoad(() => call<Roster>('GET', url + '/roster'))
  const [who, setWho] = useState('')
  const [text, setText] = useState('')
  const [task, setTask] = useState(target.slot ? 'Prepare' : 'Review')
  const dest = target.slot?.scheduled_at ?? (target.content?.airs && 'at' in target.content.airs ? target.content.airs.at : null)
  const [deadline, setDeadline] = useState(isoToZoned(new Date(dest && +new Date(dest) > Date.now() + 3_600_000 ? Math.min(Date.now() + 86400000, +new Date(dest) - 3600000) : Date.now() + 86400000).toISOString(), tz))
  const { run, busy } = useDo()
  const when = zonedToIso(deadline, tz)
  const submit = async () => {
    const ref = target.slot ? { slot_id: target.slot.id, expected_key: target.slot.details_key } : { content_id: target.content.id, rev: target.content.latest_rev }
    if (await run(() => call<Request>('POST', url, { ...ref, task, text, assignee: Number(who), due_at: when }), 'Request added to Home')) {
      window.dispatchEvent(new Event('team-work'))
      close()
    }
  }
  return <div className="stack">
    <strong>{target.slot ? (target.slot.default_title || 'Service') + ' · ' + dateShort(target.slot.scheduled_at, tz) : target.content.title + ' · Revision ' + target.content.latest_rev}</strong>
    <Field label="Task"><select className="select" value={task} onChange={e => setTask(e.target.value)}>
      {(target.slot ? ['Prepare','Record','Design','Produce'] : ['Review','Design','Produce','Follow up']).map(t => <option key={t}>{t}</option>)}
    </select></Field>
    <Field label="Assign to"><select className="select" value={who} onChange={e => setWho(e.target.value)}>
      <option value="">Choose a teammate…</option>
      {roster.data?.people.map(p => <option key={p.id} value={p.id}>{p.name} · {roleLabel(p.role)}{p.id === roster.data?.me ? ' (you)' : ''}</option>)}
    </select></Field>
    {roster.error && <Notice tone="warn">{roster.error}</Notice>}
    <Field label={'Due in ' + tz}><input className="input" type="datetime-local" value={deadline} onChange={e => setDeadline(e.target.value)} /></Field>
    <Field label="What should they check?"><textarea className="textarea" rows={3} value={text} maxLength={2000} onChange={e => setText(e.target.value)} /></Field>
    <p className="muted">The request appears on Home for this teammate. You, the assignee and Admins can read the thread. Only an Owner or Admin can approve.</p>
    <button className="btn primary" disabled={!who || !when || busy} onClick={() => void submit()}>Assign task</button>
  </div>
}

function Thread({ r, reload }: { r: Request; reload: () => void }) {
  const { me, go, content } = useStore()
  const tz = me.org.timezone
  const { run, busy } = useDo()
  const [text, setText] = useState('')
  const [second, setSecond] = useState('')
  const c = content.find(x => x.id === r.content_id)
  const close = r.requester || can(me, 'content.approve')
  const act = async (action: string) => {
    if (await run(() => call<Request>('POST', url + '/' + r.id + '/feedback', { action, text, second: second === '' ? null : Number(second) }), action === 'remind' ? 'Reminder added to Home' : 'Updated')) {
      setText(''); setSecond(''); reload()
    }
  }
  return <div className="stack">
    <div className="cluster"><Pill tone={r.stale ? '' : r.status === 'changes' ? 'warn' : 'gold'}>{r.stale ? 'Earlier version' : words[r.status]}</Pill><b>{r.task} · {version(r, tz)}</b></div>
    <span className="muted">{r.requested_by} → {r.assigned_to} · {due(r, tz)}</span>
    {r.messages.map((m,i) => <div className="feedback" key={i}>
      <span className="faint">{m.name} · {words[m.kind]} · {dateShort(m.at, tz)}, {timeOf(m.at, tz)}</span>
      {m.second !== null && <Pill>{clock(m.second)}</Pill>}
      {m.text && <p>{m.text}</p>}
    </div>)}
    {r.stale && <Notice>This request stays with the original version. Start a new request for current work.</Notice>}
    {active(r) && !r.stale && <>
      <Field label="Feedback"><textarea className="textarea" rows={3} value={text} maxLength={2000} onChange={e => setText(e.target.value)} /></Field>
      {c?.media_id && <Field label="Time in the recording (seconds, optional)"><input className="input" type="number" min={0} max={86400} value={second} onChange={e => setSecond(e.target.value)} /></Field>}
      <div className="cluster">
        <button className="btn sm" disabled={!text.trim() || busy} onClick={() => void act('comment')}>Add comment</button>
        {r.mine && <button className="btn sm" disabled={busy || !text.trim()} onClick={() => void act('changes')}>Request changes</button>}
        {r.mine && <button className="btn sm primary" disabled={busy} onClick={() => void act('done')}>Mark complete</button>}
        {close && !r.mine && <button className="btn sm" disabled={busy} onClick={() => void act('remind')}>Remind on Home</button>}
      </div>
      <span className="faint">Feedback never approves or schedules a service.</span>
    </>}
    <div className="cluster">
      {c && !c.archived_at && <button className="btn sm" onClick={() => go(c.kind === 'broadcast' ? 'service' : 'content', { content: c.id })}>Open {r.stale ? 'latest version' : c.kind === 'broadcast' ? 'service' : 'post'}</button>}
      {r.slot_id && !r.stale && <button className="btn sm" onClick={() => go('services', { view: 'upcoming' })}>Upcoming dates</button>}
      {active(r) && close && <button className="btn sm quiet" disabled={busy} onClick={() => void act('close')}>Close request</button>}
    </div>
  </div>
}

export function TeamWork({ item, review = false }: { item?: Content; review?: boolean }) {
  const { me } = useStore()
  const allowed = can(me, 'content.write')
  const data = useLoad(() => allowed ? call<Request[]>('GET', url + (item ? '?content_id=' + item.id : '')) : Promise.resolve([]))
  const [show, setShow] = useState<number | null>(null)
  useEffect(() => {
    if (!allowed) return
    const reload = () => { if (!document.hidden) void data.reload() }
    const id = setInterval(reload, 30_000)
    window.addEventListener('team-work', reload)
    return () => { clearInterval(id); window.removeEventListener('team-work', reload) }
  }, [allowed, data.reload])
  const dataRows = data.data ?? []
  const current = dataRows.find(r => r.id === show)
  const rows = review ? dataRows.filter(r => r.rev === item?.latest_rev && r.messages.length > 1) : dataRows
  if (!allowed || (!rows.length && (!item || review))) return null
  const tz = me.org.timezone
  const list = (items: Request[]) => items.length > 0 && <div className="list">{items.map(r => {
    const last = r.messages.at(-1)
    return <button className="row" key={r.id} onClick={() => setShow(r.id)}>
      <Glyph name={last?.kind === 'remind' ? 'bell' : 'people'} tone={r.stale || r.status === 'changes' || +new Date(r.due_at) < Date.now() ? 'warn' : ''} />
      <span className="row-main"><span className="row-title">{r.task} · {item ? r.assigned_to : r.title}</span>
        <span className="muted">{version(r, tz)} · {r.stale ? 'Earlier version' : words[r.status]} · {r.mine ? 'You' : r.assigned_to} · {due(r, tz)}</span>
        {last && <span className="faint clip">{last.kind === 'remind' ? 'Reminder · ' : ''}{last.text}</span>}
      </span><Icon name="chevron" size={18} />
    </button>
  })}</div>
  const mine = rows.filter(r => r.mine || (r.requester && r.status === 'changes'))
  const others = rows.filter(r => !mine.includes(r))
  return <>
    {item ? <div className="stack-s">{!review && <div className="spread"><strong>Team review</strong><AssignmentButton target={{ content: item }} /></div>}{list(rows)}</div> : <>
      {mine.length > 0 && <Section title="Assigned to you" count={mine.length}>{list(mine)}</Section>}
      {others.length > 0 && <Section title="Waiting for the team" count={others.length}>{list(others)}</Section>}
    </>}
    {data.error && <Notice tone="warn">{data.error}</Notice>}
    {current && <Sheet title={current.title} eyebrow="Team request" onClose={() => setShow(null)}>
      <Thread key={current.id} r={current} reload={() => { void data.reload(); window.dispatchEvent(new Event('team-work')) }} />
    </Sheet>}
  </>
}
