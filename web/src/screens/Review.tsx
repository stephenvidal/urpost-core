import { useState } from 'react'
import { api, can, type Content } from '../api'
import { useStore } from '../store'
import { Icon, Notice, Pill, Sheet, dateShort, timeOf, useDo } from '../ui'
import { type Platform } from '../api'
import { VersionsView } from './PostAI'
import { PostPreview } from './PostPreview'

/** One-step review: the words, the video and the thumbnail of the exact revision, with one Approve.
 *  Approving binds to that revision only. If someone edits it meanwhile, the server refuses and it is shown again. */
export function ReviewSheet({ startId, onClose }: { startId: number; onClose: () => void }) {
  const { me, content, entries, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const waiting = () => content.filter((c) => !c.archived_at && !c.revisions[c.revisions.length - 1].approved)
  const [id, setId] = useState(startId)
  const c: Content | undefined = content.find((x) => x.id === id) ?? waiting()[0]
  if (!c) return <Sheet title="All reviewed" onClose={onClose}><Notice tone="ok">Nothing is waiting for approval.</Notice><button className="btn primary" onClick={onClose}>Done</button></Sheet>
  const rev = c.revisions[c.revisions.length - 1]
  const mine = entries.filter((e) => e.content_id === c.id && e.status === 'scheduled')
  const left = waiting().filter((x) => x.id !== c.id)
  const may = can(me, 'content.approve')
  const approve = async () => {
    // `run` answers undefined when the call failed, so this returns true on success: before (Dec 10, 2026) it returned
    // nothing, the sheet never moved on, and it kept saying "needs approval" after the Approved toast.
    const done = await run(async () => { await api.approve(c.id, rev.rev); await refresh(); return true }, 'Approved')
    if (done === undefined) return
    if (left.length) setId(left[0].id); else onClose()
  }
  return (
    <Sheet title={c.title || `Content ${c.id}`} eyebrow={`Review · ${left.length ? `${left.length} more after this` : 'last one'}`} onClose={onClose}>
      <div className="cluster"><Pill tone="warn">{rev.rev > 1 ? 'Edited, needs approval' : 'Needs approval'}</Pill><span className="faint">Revision {rev.rev}</span></div>
      {mine.length > 0 && <p className="muted">Goes out {mine.map((e) => `${dateShort(e.scheduled_at, tz)}, ${timeOf(e.scheduled_at, tz)}`).join('; ')} once approved.</p>}
      {rev.media_id && <video className="review-video" src={`/api/library/${rev.media_id}/file`} controls playsInline preload="metadata" />}
      {(c.kind !== 'post' || rev.media_id || rev.thumbnail_id) && <div className="review-thumb">
        {rev.thumbnail_id ? <img src={`/api/library/${rev.thumbnail_id}/file`} alt="Thumbnail" /> : <span className="faint">No thumbnail yet. YouTube picks a frame. Choose one in the post's page.</span>}
      </div>}
      {c.kind === 'post' ? <PostPreview key={`${c.id}:${rev.rev}`} title={c.title} text={rev.body} versions={(rev.data?.versions ?? {}) as Partial<Record<Platform, string>>} mediaId={rev.media_id ?? c.media_id} at={mine[0]?.scheduled_at ?? c.plan?.at} /> : <p className="review-body">{rev.body}</p>}
      <VersionsView data={rev.data} />
      <Notice>Approving covers exactly these words, video and thumbnail. Any later edit makes a new version that needs approval again.</Notice>
      <div className="cluster">
        {may ? <button className="btn primary" disabled={busy} onClick={() => void approve()}><Icon name="check" size={18} />{left.length ? 'Approve and next' : 'Approve'}</button> : <span className="muted">An Admin approves this.</span>}
        {left.length > 0 && <button className="btn" onClick={() => setId(left[0].id)}>Skip for now</button>}
      </div>
    </Sheet>
  )
}
