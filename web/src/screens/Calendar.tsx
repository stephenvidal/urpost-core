import { useCallback, useEffect, useState } from 'react'
import { api, can, type Channel, type Content, type Entry, type Me } from '../api'
import { Badge, Card, Err, Field, useAction, when } from '../ui'

export function CalendarScreen({ me }: { me: Me }) {
  const [entries, setEntries] = useState<Entry[] | null>(null)
  const [content, setContent] = useState<Content[]>([])
  const [channels, setChannels] = useState<Channel[]>([])
  const [f, setF] = useState({ key: '', at: '', dest: [] as number[] })
  const { busy, error, run } = useAction()
  const load = useCallback(async () => {
    const [e, c, ch] = await Promise.all([api.calendar(), api.content(), api.channels()])
    setEntries(e); setContent(c); setChannels(ch)
  }, [])
  useEffect(() => { void run(load) }, [run, load])

  // Only approved revisions can be scheduled; each approved revision is its own choice.
  const choices = content.flatMap((c) =>
    c.revisions.filter((r) => r.approved).map((r) => ({ key: `${c.id}:${r.rev}`, label: `${c.title || `Content ${c.id}`} (revision ${r.rev})` })))
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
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
              {channels.length === 0 ? <p className="muted">Add a channel first (Channels tab).</p> : (
                <div className="row" role="group" aria-label="Where">
                  {channels.map((c) => (
                    <label key={c.id} className="row"><input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={f.dest.includes(c.id)}
                      onChange={(e) => setF({ ...f, dest: e.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) })} />{c.name}</label>))}
                </div>
              )}
              <p className="muted">It is sent at that time, exactly as approved. If the server misses it by more than 2 hours it is held for you instead.</p>
              <button className="primary" disabled={busy || !f.key || !f.at || f.dest.length === 0}>Schedule</button>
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
                <Badge tone={e.status === 'published' || e.status === 'scheduled' ? 'ok' : e.status === 'cancelled' ? 'muted' : 'warn'}>{e.status}</Badge></div>
              <div className="muted">{when(e.scheduled_at, me.org.timezone)} ({me.org.timezone}) · revision {e.rev}</div>
              {e.note && <p className="err" style={{ color: 'var(--warn)' }}>{e.note}</p>}
              {e.deliveries.length === 0 ? <div className="muted">To: {e.destinations.map(channelName).join(', ') || 'no channel'}</div> :
                e.deliveries.map((d) => (
                  <div key={d.channel_id} className="muted">
                    {channelName(d.channel_id)}: {d.status}{d.url && <> · <a href={d.url} target="_blank" rel="noreferrer">open</a></>}{d.error && <> · {d.error}</>}
                    {can(me, 'schedule.edit') && (d.status === 'unknown' || d.status === 'failed') && (
                      <span className="row">
                        {d.status === 'unknown' && <button onClick={() => void run(async () => { await api.resolve(e.id, d.channel_id, 'sent'); await load() })}>It was posted</button>}
                        <button onClick={() => void run(async () => { await api.resolve(e.id, d.channel_id, 'resend'); await load() })}>Send again</button>
                      </span>)}
                  </div>))}
              {can(me, 'schedule.edit') && (e.status === 'scheduled' || e.status === 'held') && (
                <button className="danger" onClick={() => void run(async () => { await api.changeEntry(e.id, { status: 'cancelled' }); await load() })}>Cancel</button>)}
              {can(me, 'schedule.edit') && (e.status === 'partial' || e.status === 'failed') && (
                <button onClick={() => void run(async () => { await api.retryEntry(e.id); await load() })}>Try the failed ones again</button>)}
            </div>))}
      </Card>
    </>
  )
}
