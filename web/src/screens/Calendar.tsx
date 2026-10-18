import { useCallback, useEffect, useState } from 'react'
import { api, can, type Content, type Entry, type Me } from '../api'
import { Badge, Card, Err, Field, useAction, when } from '../ui'

const DESTINATIONS = ['youtube', 'facebook', 'instagram']

export function CalendarScreen({ me }: { me: Me }) {
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [content, setContent] = useState<Content[]>([])
  const [f, setF] = useState({ key: '', at: '', dest: [] as string[] })
  const { busy, error, run } = useAction()
  const load = useCallback(async () => {
    const [e, c] = await Promise.all([api.calendar(), api.content()])
    setEntries(e); setContent(c)
  }, [])
  useEffect(() => { void run(load) }, [run, load])

  // Only approved revisions can be scheduled; each approved revision is its own choice.
  const choices = content.flatMap((c) =>
    c.revisions.filter((r) => r.approved).map((r) => ({ key: `${c.id}:${r.rev}`, label: `${c.title || `Content ${c.id}`} (revision ${r.rev})` })))
  const title = (id: number) => content.find((c) => c.id === id)?.title || `Content ${id}`

  return (
    <>
      <h1>Calendar</h1>
      <Err text={error} />
      {can(me, 'schedule.edit') && (
        <Card title="Schedule something approved">
          {choices.length === 0 ? <p className="muted">Approve some content first. Only approved revisions can be scheduled.</p> : (
            <form onSubmit={async (e) => {
              e.preventDefault()
              const [id, rev] = f.key.split(':').map(Number)
              // datetime-local has no zone; the browser's zone is made explicit here
              const ok = await run(async () => {
                await api.schedule({ content_id: id, rev, scheduled_at: new Date(f.at).toISOString(), destinations: f.dest })
                await load(); return true })
              if (ok) setF({ key: '', at: '', dest: [] })
            }}>
              <Field label="What"><select value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} required>
                <option value="" disabled>Choose…</option>
                {choices.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
              <Field label={`When (${Intl.DateTimeFormat().resolvedOptions().timeZone})`}>
                <input type="datetime-local" value={f.at} onChange={(e) => setF({ ...f, at: e.target.value })} required /></Field>
              <div className="row" role="group" aria-label="Where">
                {DESTINATIONS.map((d) => (
                  <label key={d} className="row"><input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={f.dest.includes(d)}
                    onChange={(e) => setF({ ...f, dest: e.target.checked ? [...f.dest, d] : f.dest.filter((x) => x !== d) })} />{d}</label>))}
              </div>
              <p className="muted">Scheduling records the plan. Publishing to the platforms comes in the next step.</p>
              <button className="primary" disabled={busy || !f.key || !f.at}>Schedule</button>
            </form>
          )}
        </Card>
      )}
      <Card title="Coming up">
        {entries === null ? <p className="muted">Loading…</p> : entries.length === 0 ? <p className="muted">Nothing scheduled.</p> :
          entries.map((e) => (
            <div className="item" key={e.id}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <h3>{title(e.content_id)}</h3>
                <Badge tone={e.status === 'scheduled' ? 'ok' : 'muted'}>{e.status}</Badge></div>
              <div className="muted">{when(e.scheduled_at, me.org.timezone)} ({me.org.timezone}) · revision {e.rev} · {e.destinations.join(', ') || 'no destination yet'}</div>
              {can(me, 'schedule.edit') && e.status === 'scheduled' && (
                <button className="danger" onClick={() => void run(async () => { await api.changeEntry(e.id, { status: 'cancelled' }); await load() })}>Cancel</button>)}
            </div>))}
      </Card>
    </>
  )
}
