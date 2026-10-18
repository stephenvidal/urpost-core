import { useEffect, useState } from 'react'
import { aiOf, api, can, type Content } from '../api'
import { STAGE_LABEL, STAGE_TONE, stageOf, useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, PageHead, Path, Pill, Sheet, Skeleton, timeOf, useDo, useLoad } from '../ui'

type Filter = 'all' | 'needs' | 'approved'

export function ContentScreen() {
  const { me, content, entries, ready, refresh, go, open, clearOpen } = useStore()
  const [filter, setFilter] = useState<Filter>('all')
  const [selected, setSelected] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  const tz = me.org.timezone

  useEffect(() => {
    if (open?.content) { setSelected(open.content); clearOpen() }
  }, [open, clearOpen])

  const shown = content.filter((c) => {
    const st = stageOf(c, entries)
    return filter === 'all' || (filter === 'needs' ? st === 'needs' || st === 'edited' : st !== 'needs' && st !== 'edited')
  })
  const current = content.find((c) => c.id === selected)

  return (
    <>
      <PageHead eyebrow="Content" title="What we say">
        {can(me, 'brand.write') && <button className="btn sm quiet" onClick={() => go('brand')}><Icon name="spark" size={18} />Brand voice</button>}
        {can(me, 'content.write') && <button className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" size={18} />New</button>}
      </PageHead>
      <div><div className="seg" role="group" aria-label="Filter">
        {(['all', 'needs', 'approved'] as Filter[]).map((f) => (
          <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)}>{f === 'all' ? 'All' : f === 'needs' ? 'Needs approval' : 'Approved'}</button>
        ))}
      </div></div>

      {!ready ? <Skeleton rows={4} /> : shown.length === 0 ? (
        <Empty icon="content" title={content.length ? 'Nothing here' : 'No content yet'} action={can(me, 'content.write') && !content.length ? <button className="btn primary" onClick={() => setCreating(true)}>Write the first one</button> : undefined}>
          {content.length ? 'Try another filter.' : 'Posts and broadcast descriptions you write appear here, ready for approval.'}
        </Empty>
      ) : (
        <div className="list">
          {shown.map((c) => {
            const st = stageOf(c, entries)
            const last = c.revisions[c.revisions.length - 1]
            return (
              <button className="row" key={c.id} onClick={() => setSelected(c.id)}>
                <Glyph name={c.kind === 'post' ? 'content' : 'video'} tone={STAGE_TONE[st] === 'warn' ? 'warn' : ''} />
                <span className="row-main">
                  <span className="row-title">{c.title || `Content ${c.id}`}</span>
                  <span className="muted clip">{last.body}</span>
                  <span className="faint">Revision {last.rev} · {dateShort(last.created_at, tz)}</span>
                </span>
                <Pill tone={STAGE_TONE[st]}>{STAGE_LABEL[st]}</Pill>
              </button>
            )
          })}
        </div>
      )}

      {current && <DetailSheet c={current} onClose={() => setSelected(null)} onSchedule={() => { setSelected(null); go('calendar', { schedule: true }) }} />}
      {creating && <NewSheet onClose={() => setCreating(false)} onSaved={async (c) => { await refresh(); setCreating(false); setSelected(c.id) }} />}
    </>
  )
}

function DetailSheet({ c, onClose, onSchedule }: { c: Content; onClose: () => void; onSchedule: () => void }) {
  const { me, entries, refresh } = useStore()
  const tz = me.org.timezone
  const last = c.revisions[c.revisions.length - 1]
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(last.body)
  const { busy, run } = useDo()
  const st = stageOf(c, entries)
  const steps = [
    { label: 'Written', done: true },
    { label: 'Approved', done: last.approved },
    { label: 'Scheduled', done: st === 'scheduled' || st === 'sent' },
    { label: 'Sent', done: st === 'sent' },
  ]
  return (
    <Sheet title={c.title || `Content ${c.id}`} eyebrow={c.kind === 'post' ? 'Post' : c.media_id ? 'Live broadcast' : 'Broadcast description'} onClose={onClose}>
      <Path steps={steps} />
      {editing ? (
        <div className="stack">
          <textarea className="textarea" value={text} onChange={(e) => setText(e.target.value)} aria-label="Text" />
          <p className="muted">Saving makes revision {last.rev + 1}. It needs approval again; earlier revisions stay exactly as they were.</p>
          <div className="cluster">
            <button className="btn primary" disabled={busy || text === last.body} onClick={async () => {
              if (await run(() => api.edit(c.id, text), `Saved as revision ${last.rev + 1}`)) { await refresh(); setEditing(false) }
            }}>Save new revision</button>
            <button className="btn" onClick={() => { setText(last.body); setEditing(false) }}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="stack">
          <p className="body-text">{last.body}</p>
          <AIDetails c={c} />
          <div className="cluster">
            {last.approved
              ? <Pill tone="ok">Revision {last.rev} approved</Pill>
              : <Pill tone="warn">Revision {last.rev} needs approval</Pill>}
          </div>
          <div className="cluster">
            {can(me, 'content.approve') && !last.approved && (
              <button className="btn primary" disabled={busy} onClick={async () => {
                if (await run(() => api.approve(c.id, last.rev), `Revision ${last.rev} approved`)) await refresh()
              }}><Icon name="check" size={18} />Approve revision {last.rev}</button>
            )}
            {can(me, 'schedule.edit') && last.approved && <button className="btn primary" onClick={onSchedule}><Icon name="calendar" size={18} />Schedule</button>}
            {can(me, 'content.write') && <button className="btn" onClick={() => { setText(last.body); setEditing(true) }}><Icon name="edit" size={18} />Edit</button>}
          </div>
        </div>
      )}
      {c.revisions.length > 1 && (
        <div className="stack">
          <p className="eyebrow"><Icon name="history" size={14} /> History</p>
          <div className="list">
            {[...c.revisions].reverse().map((r) => (
              <div className="row" key={r.rev} style={{ alignItems: 'flex-start' }}>
                <span className="row-main">
                  <span className="spread"><span className="row-title">Revision {r.rev}</span><Pill tone={r.approved ? 'ok' : ''}>{r.approved ? 'Approved' : 'Not approved'}</Pill></span>
                  <span className="faint">{dateShort(r.created_at, tz)}, {timeOf(r.created_at, tz)} · {r.author_kind === 'addon' ? (r.author_name ?? 'an add-on') : 'a person'}</span>
                  <span className="muted" style={{ overflowWrap: 'anywhere' }}>{r.body}</span>
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </Sheet>
  )
}

/** What the AI drafts add-on kept beside a draft: the moment a clip comes from, or the other title ideas. */
function AIDetails({ c }: { c: Content }) {
  const ai = aiOf(c.revisions[0])
  if (!ai) return null
  const first = c.revisions[0]
  return (
    <div className="ai-box stack-s">
      <span className="eyebrow"><Icon name="spark" size={14} /> {first.author_name ?? 'AI drafts'} wrote the first draft</span>
      {ai.part === 'clip' && (
        <>
          <span className="row-title">Clip from {mmss(ai.start ?? 0)} to {mmss(ai.end ?? 0)}</span>
          {ai.quote && <blockquote className="quote">“{ai.quote}”</blockquote>}
          <span className="faint">The clip video itself comes with the clips add-on. Until then this is the caption for it.</span>
        </>
      )}
      {ai.part === 'video' && (ai.title_options?.length ?? 0) > 0 && (
        <>
          <span className="row-title">Other title ideas</span>
          <ul className="ideas">{ai.title_options!.map((t) => <li key={t}>{t}</li>)}</ul>
        </>
      )}
      {(ai.notes ?? []).map((n) => <span key={n} className="faint">{n}.</span>)}
    </div>
  )
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

function NewSheet({ onClose, onSaved }: { onClose: () => void; onSaved: (c: Content) => void }) {
  const media = useLoad(() => api.library())
  const [f, setF] = useState({ kind: 'post', title: '', body: '', media_id: '' })
  const { busy, run } = useDo()
  return (
    <Sheet title="New content" eyebrow="Draft" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        const c = await run(() => api.createContent({ ...f, media_id: f.media_id ? Number(f.media_id) : null }), 'Draft saved')
        if (c) onSaved(c)
      }}>
        <Field label="Type"><select className="select" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="post">Post</option><option value="broadcast">Live broadcast (plays a recording)</option></select></Field>
        <Field label="Title"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required /></Field>
        <Field label="Text"><textarea className="textarea" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} required /></Field>
        <Field label={f.kind === 'broadcast' ? 'Recording to play live' : 'Library file (optional)'}><select className="select" value={f.media_id} required={f.kind === 'broadcast'} onChange={(e) => setF({ ...f, media_id: e.target.value })}>
          <option value="">{f.kind === 'broadcast' ? 'Choose a recording…' : 'None'}</option>{(media.data ?? []).filter((m) => f.kind !== 'broadcast' || m.kind === 'recording').map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}</select></Field>
        <button className="btn primary block" disabled={busy}>Save draft</button>
      </form>
    </Sheet>
  )
}
