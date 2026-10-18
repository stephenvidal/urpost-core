import { useCallback, useEffect, useState } from 'react'
import { api, can, type Content, type Me, type Media } from '../api'
import { Badge, Card, Err, Field, useAction, when } from '../ui'

function status(c: Content) {
  const last = c.revisions[c.revisions.length - 1]
  if (last?.approved) return <Badge tone="ok">Approved</Badge>
  if (c.latest_approved_rev) return <Badge tone="warn">Edited, needs approval</Badge>
  return <Badge tone="warn">Needs approval</Badge>
}

function New({ me, media, onSaved }: { me: Me; media: Media[]; onSaved: (c: Content) => void }) {
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ kind: 'post', title: '', body: '', media_id: '' })
  const { busy, error, run } = useAction()
  if (!can(me, 'content.write')) return null
  if (!open) return <button className="primary" onClick={() => setOpen(true)}>New content</button>
  return (
    <Card title="New content">
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          const c = await run(() => api.createContent({ ...f, media_id: f.media_id ? Number(f.media_id) : null }))
          if (c) { setF({ kind: 'post', title: '', body: '', media_id: '' }); setOpen(false); onSaved(c) }
        }}
      >
        <div className="row">
          <div className="grow"><Field label="Type">
            <select value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="post">Post</option><option value="broadcast">Broadcast description</option>
            </select></Field></div>
          <div className="grow"><Field label="Library file (optional)">
            <select value={f.media_id} onChange={(e) => setF({ ...f, media_id: e.target.value })}>
              <option value="">None</option>
              {media.map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}
            </select></Field></div>
        </div>
        <Field label="Title"><input value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required /></Field>
        <Field label="Text"><textarea value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} required /></Field>
        <Err text={error} />
        <div className="row"><button className="primary" disabled={busy}>Save draft</button>
          <button type="button" onClick={() => setOpen(false)}>Cancel</button></div>
      </form>
    </Card>
  )
}

function Item({ me, c, onChange }: { me: Me; c: Content; onChange: (c: Content) => void }) {
  const last = c.revisions[c.revisions.length - 1]
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(last.body)
  const { busy, error, run } = useAction()
  return (
    <div className="item">
      <div className="row" style={{ justifyContent: 'space-between' }}>
        <h3>{c.title || `Content ${c.id}`}</h3>{status(c)}
      </div>
      <div className="muted">{c.kind === 'post' ? 'Post' : 'Broadcast description'} · revision {last.rev} · {when(last.created_at)}</div>
      {editing ? (
        <>
          <textarea value={text} onChange={(e) => setText(e.target.value)} aria-label="Text" />
          <p className="muted">Saving makes revision {last.rev + 1}. Earlier revisions stay as they were.</p>
          <div className="row">
            <button className="primary" disabled={busy || text === last.body} onClick={async () => {
              const n = await run(() => api.edit(c.id, text)); if (n) { setEditing(false); onChange(n) } }}>Save as new revision</button>
            <button onClick={() => { setText(last.body); setEditing(false) }}>Cancel</button>
          </div>
        </>
      ) : (
        <p className="body">{last.body}</p>
      )}
      <Err text={error} />
      {!editing && (
        <div className="row">
          {can(me, 'content.write') && <button onClick={() => { setText(last.body); setEditing(true) }}>Edit</button>}
          {can(me, 'content.approve') && !last.approved && (
            <button className="primary" disabled={busy} onClick={async () => {
              const n = await run(() => api.approve(c.id, last.rev)); if (n) onChange(n) }}>Approve revision {last.rev}</button>
          )}
        </div>
      )}
      {c.revisions.length > 1 && (
        <details>
          <summary className="muted">History ({c.revisions.length} revisions)</summary>
          {[...c.revisions].reverse().map((r) => (
            <div key={r.rev} className={`rev ${r.approved ? 'approved' : ''}`}>
              <div className="muted">Revision {r.rev} · {when(r.created_at)} · {r.approved ? 'approved' : 'not approved'}</div>
              <div className="body">{r.body}</div>
            </div>
          ))}
        </details>
      )}
    </div>
  )
}

export function ContentScreen({ me }: { me: Me }) {
  const [items, setItems] = useState<Content[] | null>(null)
  const [media, setMedia] = useState<Media[]>([])
  const { error, run } = useAction()
  const load = useCallback(async () => {
    const [c, m] = await Promise.all([api.content(), api.library()])
    setItems(c); setMedia(m)
  }, [])
  useEffect(() => { void run(load) }, [run, load])
  const replace = (n: Content) => setItems((cur) => (cur ?? []).map((c) => (c.id === n.id ? n : c)))
  return (
    <>
      <h1>Content</h1>
      <Err text={error} />
      <New me={me} media={media} onSaved={(c) => setItems((cur) => [c, ...(cur ?? [])])} />
      <Card>
        {items === null ? <p className="muted">Loading…</p> : items.length === 0 ? <p className="muted">Nothing yet.</p> :
          items.map((c) => <Item key={c.id} me={me} c={c} onChange={replace} />)}
      </Card>
    </>
  )
}
