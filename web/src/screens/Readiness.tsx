import { useState } from 'react'
import { api, can, type Content, type Entry } from '../api'
import { useStore, type SvcPage } from '../store'
import { Glyph, Pill, Section, useDo } from '../ui'
import { ThumbnailStudio, thumbnailBuilderAvailable } from './CoverPanel'

type Fix = { label: string; primary?: boolean; run: () => void | Promise<void> }
type Check = { key: string; label: string; short?: string; ok: boolean; detail?: string; fixes: Fix[]; waiting?: string }

/** Is the next service ready to air? Each line is true or false from what the server holds; missing ones are listed, not
 *  hidden, and each has the one-tap fix for it right there (a person still approves: nothing here approves by itself). */
export function useReadiness(entry: Entry | null, content: Content | undefined, onReview: (id: number) => void, scheduled = false) {
  const { me, go, channels, content: all, refresh } = useStore()
  const [building, setBuilding] = useState(false)
  const { busy, run } = useDo()
  // Home names what will air if nobody acts. The service checklist helps finish the latest draft.
  const last = content?.revisions[content.revisions.length - 1]
  const rev = scheduled && entry?.rev ? content?.revisions.find((r) => r.rev === entry.rev) : last
  const open = (svc: SvcPage) => content && go('service', { content: content.id, svc })
  const mayWrite = can(me, 'content.write') && !!content && !content.archived_at
  const before = content ? lastThumbnail(content, all) : null
  const setThumb = (id: number) => run(async () => { await api.setCovers(content!.id, { expected_rev: last!.rev, upcoming_mode: 'custom', upcoming_thumbnail_id: id }); await refresh() }, 'Thumbnail chosen. It needs approving with the rest.')
  const dests = (entry?.destinations ?? []).map((id) => channels.find((c) => c.id === id)).filter((c): c is NonNullable<typeof c> => !!c)
  // A login that ends before the service starts is as good as broken for it.
  const endsFirst = (c: (typeof dests)[number]) => !!c.login_expires_at && !!entry && +new Date(c.login_expires_at) <= +new Date(entry.scheduled_at)
  const broken = dests.filter((c) => c.status !== 'connected' || endsFirst(c))
  const checks: Check[] = [
    { key: 'video', short: 'Recording', label: 'Video in the library', ok: !!(rev?.media_id ?? content?.media_id), fixes: mayWrite ? [{ label: 'Choose a video', primary: true, run: () => open('airs') }] : [] },
    { key: 'words', short: 'Words', label: 'Title and description', ok: !!(rev?.title || content?.title) && !!rev?.body.trim(), fixes: mayWrite ? [{ label: 'Write them', primary: true, run: () => open('words') }] : [] },
    { key: 'thumb', short: 'Thumbnail', label: 'Thumbnail (optional)', ok: !!rev?.thumbnail_id, fixes: mayWrite ? [
      ...(thumbnailBuilderAvailable && can(me, 'library.write') ? [{ label: 'Auto-design', primary: true, run: () => setBuilding(true) }] : []),
      ...(before ? [{ label: `Use ${before.label}`, run: () => setThumb(before.id) }] : []),
    ] : [] },
    { key: 'channels', short: 'Channels', label: 'Channels picked', ok: dests.length > 0 && dests.length === entry?.destinations.length, fixes: can(me, 'schedule.edit') ? [{ label: 'Pick channels', primary: true, run: () => (entry ? go('services', { entry: entry.id }) : content && go('service', { content: content.id, svc: 'golive' })) }] : [] },
    { key: 'logins', short: 'Logins', label: 'Channel logins working', ok: dests.length > 0 && broken.length === 0, detail: broken.length ? broken.map((c) => `${c.name}: ${c.status === 'error' ? 'login stopped working' : c.status === 'connected' ? 'login expires before the service' : 'not checked yet'}`).join(' · ') : undefined,
      fixes: dests.length && can(me, 'channels.manage') ? [{ label: broken.some((c) => c.status === 'error' || endsFirst(c)) ? 'Reconnect' : 'Check login', primary: true, run: () => go('channels') }] : [] },
    { key: 'approved', short: 'Approved', label: 'Approved by an Admin', ok: !!rev?.approved, detail: !rev?.approved && entry?.rev && rev?.rev !== entry.rev ? `Revision ${entry.rev} stays scheduled until an Admin approves this edit.` : undefined,
      fixes: content && can(me, 'content.approve') ? [{ label: 'Review and approve', primary: true, run: () => onReview(content.id) }] : [], waiting: can(me, 'content.approve') ? undefined : 'Waiting on an Admin' },
  ]
  const missing = checks.filter((c) => !c.ok)
  const builder = building && content && last ? <ThumbnailStudio title={content.title} seriesId={content.series_id} contentId={content.id} mediaId={last.media_id ?? content.media_id}
    onClose={() => setBuilding(false)} onAttach={async (id) => { await setThumb(id); setBuilding(false) }} /> : null
  return { checks, missing, busy, builder }
}

/** Is this service ready to air? Each line is true or false from what the server holds; missing ones are listed, not
 *  hidden, and each has the one-tap fix for it right there (a person still approves: nothing here approves by itself). */
export function Readiness({ entry, content, onReview }: { entry: Entry | null; content?: Content; onReview: (id: number) => void }) {
  const { checks, missing, busy, builder } = useReadiness(entry, content, onReview)
  return (
    <Section title={missing.length ? `Preparation · ${checks.length - missing.length} of ${checks.length}` : 'Preparation complete'}>
      {content && entry?.rev && content.latest_rev !== entry.rev && <span className="faint">Checking revision {content.latest_rev}. Revision {entry.rev} is {entry.status === 'held' ? 'on hold' : 'on the calendar'}.</span>}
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
      {builder}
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

