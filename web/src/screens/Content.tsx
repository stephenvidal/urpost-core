import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { aiOf, ApiError, api, can, clipOf, type Airs, type PlanBody, type Platform, type ArticleCheck, type CinematicInfo, type ClipCut, type Content } from '../api'
import { STAGE_LABEL, STAGE_TONE, stageOf, useStore } from '../store'
import { dateLong, dateShort, Empty, Field, Glyph, Icon, DeleteAll, DeleteForGood, Notice, PageHead, Prose, Path, Pill, Sheet, Skeleton, Tabs, timeOf, useDo, useLoad, useToast } from '../ui'
import { CoverPanel, ThumbnailStudio, thumbnailBuilderAvailable } from './CoverPanel'
import { Designer, JobStatus } from './Library'
import { Board, MakePostsSheet, WritingNow } from './Board'
import { ShareButton } from './Share'
import { SeriesTag } from './Services'
import { ReviewDone, TranscriptCheck } from './TranscriptCheck'
import { AiTools, AiWrite, PLATFORMS, PLATFORM_LIMIT, PlanFields, VersionsEditor, VersionsView, planLine } from './PostAI'
import { PostPreview } from './PostPreview'
import { FromTranscript } from './FromTranscript'
import { PreflightTab, ReceiptTab, ServiceTabBar, serviceEntry, useBroadcast, type SvcTab } from './ServiceTabs'
import { LearnFromEdit, NotLikeUs } from './LearnVoice'
import { BlackoutsPanel } from './Blackouts'
import { RecordingPanel } from './ReplaceRecording'

// The picture maker brings the designer's fonts and templates, so it loads only when a post is opened.
const PostPicture = lazy(() => import('./PostPicture').then((m) => ({ default: m.PostPicture })))

/** 87.2 -> "1:27" (minutes:seconds into the recording). */
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

type Filter = 'all' | 'needs' | 'approved' | 'archived'
type View = 'board' | 'list'

export function ContentScreen() {
  const { me, content, entries, ready, refresh, go, open, clearOpen } = useStore()
  const toast = useToast()
  const [filter, setFilter] = useState<Filter>('all')
  const [selected, setSelected] = useState<number | null>(null)
  const [creating, setCreating] = useState(false)
  const [making, setMaking] = useState<boolean | number>(false)
  const [view, setView] = useState<View>(() => { try { return localStorage.getItem('urpost.postsView') === 'list' ? 'list' : 'board' } catch { return 'board' } })
  const pick = (v: View) => { setView(v); try { localStorage.setItem('urpost.postsView', v) } catch { /* a remembered view is a convenience only */ } }
  const tz = me.org.timezone

  // A live service has its own page; posts open in their sheet.
  const openItem = (id: number) => { const c = content.find((x) => x.id === id); if (c && c.kind === 'broadcast' && c.media_id) go('service', { content: id }); else setSelected(id) }
  useEffect(() => {
    if (open?.content) { setSelected(open.content); clearOpen() }
    else if (open?.makePosts || open?.waiting) { setMaking(open.makePosts ?? true); clearOpen() }
  }, [open, clearOpen])

  const archived = content.filter((c) => c.archived_at)
  const shown = content.filter((c) => {
    if (filter === 'archived' || c.archived_at) return filter === 'archived' && !!c.archived_at
    const st = stageOf(c, entries)
    return filter === 'all' || (filter === 'needs' ? st === 'needs' || st === 'edited' : st !== 'needs' && st !== 'edited')
  })
  const current = content.find((c) => c.id === selected)

  return (
    <>
      <PageHead eyebrow={me.org.name} title="Posts" help={`posts.${view}`}>
        {can(me, 'jobs.create') && <button className="btn" onClick={() => setMaking(true)}><Icon name="spark" size={18} />Make posts from a service</button>}
        {can(me, 'content.write') && <button className="btn primary" onClick={() => setCreating(true)}><Icon name="plus" size={18} />New post</button>}
      </PageHead>
      <Tabs label="Posts" tabs={[{ id: 'board', label: 'Board' }, { id: 'list', label: 'List' }]} value={view} onChange={pick} />
      <WritingNow onOpen={openItem} />
      {view === 'board' && (ready ? <Board onOpen={openItem} onMake={() => setMaking(true)} /> : <Skeleton rows={4} />)}
      {view === 'list' && <div><div className="seg" role="group" aria-label="Filter">
        {(['all', 'needs', 'approved', ...(archived.length || filter === 'archived' ? ['archived'] : [])] as Filter[]).map((f) => (
          <button key={f} aria-pressed={filter === f} onClick={() => setFilter(f)}>{f === 'all' ? 'All' : f === 'needs' ? 'Needs approval' : f === 'approved' ? 'Approved' : 'Archived'}</button>
        ))}
      </div></div>}

      {view === 'list' && filter === 'archived' && shown.length > 0 && can(me, 'content.delete') && (
        <DeleteAll count={shown.length} what={<>Every archived post is erased with its revisions, approvals and the library files only it used. Anything that was sent or aired is kept archived, because its receipts are history.</>}
          onDelete={async () => { const r = await api.deleteAllArchived(); await refresh(); toast(`${r.deleted} deleted${r.kept ? `, ${r.kept} kept because they went out` : ''}`) }} />
      )}
      {view === 'list' && (!ready ? <Skeleton rows={4} /> : shown.length === 0 ? (
        <Empty icon="content" title={content.length ? 'Nothing here' : 'No content yet'} action={can(me, 'content.write') && !content.length ? <button className="btn primary" onClick={() => setCreating(true)}>Write the first one</button> : undefined}>
          {filter === 'archived' ? 'Archived content shows here. Nothing is archived now.' : content.length ? 'Try another filter.' : 'Posts and broadcast descriptions you write appear here, ready for approval.'}
        </Empty>
      ) : (
        <div className="list">
          {shown.map((c) => {
            const st = stageOf(c, entries)
            const last = c.revisions[c.revisions.length - 1]
            return (
              <button className="row" key={c.id} onClick={() => openItem(c.id)}>
                <Glyph name={c.kind === 'post' ? 'content' : 'video'} tone={STAGE_TONE[st] === 'warn' ? 'warn' : ''} />
                <span className="row-main">
                  <span className="row-title">{c.title || `Content ${c.id}`}</span>
                  <span className="muted clip">{last.body}</span>
                  <span className="faint">Revision {last.rev} · {dateShort(last.created_at, tz)}</span>
                </span>
                {c.archived_at ? <Pill>Archived</Pill> : <Pill tone={STAGE_TONE[st]}>{STAGE_LABEL[st]}</Pill>}
              </button>
            )
          })}
        </div>
      ))}

      {making !== false && <MakePostsSheet focus={typeof making === 'number' ? making : undefined} onOpen={openItem} onClose={() => setMaking(false)} />}
      {current && <DetailSheet c={current} onClose={() => setSelected(null)} onSchedule={() => { const id = current?.id; setSelected(null); go('calendar', { schedule: id ?? true }) }} />}
      {creating && <NewSheet onClose={() => setCreating(false)} onSaved={async (c) => { await refresh(); setCreating(false); setSelected(c.id) }} />}
    </>
  )
}

function DetailSheet({ c, onClose, onSchedule }: { c: Content; onClose: () => void; onSchedule: () => void }) {
  const { me, entries, channels, refresh } = useStore()
  const tz = me.org.timezone
  const last = c.revisions[c.revisions.length - 1]
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(last.body)
  const [name, setName] = useState(c.title)
  const savedVersions = () => ({ ...((last.data?.versions ?? {}) as Partial<Record<Platform, string>>) })
  const [versions, setVersions] = useState<Partial<Record<Platform, string>>>(savedVersions)
  const { busy, run } = useDo()
  const st = stageOf(c, entries)
  const service = c.kind === 'broadcast' && !!c.media_id
  const airs = c.airs ?? null
  const onCalendar = !!airs && (airs.state === 'scheduled' || airs.state === 'held' || airs.state === 'publishing')
  const svcEntry = service ? serviceEntry(entries, c.id) : null
  const { b: bc, reload: reloadBc } = useBroadcast(svcEntry?.id ?? null)
  const [tab, setTab] = useState<SvcTab>('details')
  const steps = service ? [
    { label: 'Title and words', done: !!c.title.trim() && !!last.body.trim() },
    { label: 'Thumbnail', done: !!last.thumbnail_id },
    { label: 'Date', done: !!airs && airs.state !== 'none' && airs.state !== 'no_date' },
    { label: 'Approved', done: last.approved },
  ] : [
    { label: 'Written', done: true },
    { label: 'Approved', done: last.approved },
    { label: 'Scheduled', done: st === 'scheduled' || st === 'sent' },
    { label: 'Sent', done: st === 'sent' },
  ]
  const wentOut = entries.some((e) => e.content_id === c.id && (e.deliveries.length > 0 || ['published', 'partial'].includes(e.status)))
  // When it goes out (its scheduled time, else the plan's suggestion) and the platforms it is meant for, for the preview.
  const when = entries.find((e) => e.content_id === c.id && e.status !== 'cancelled')
  const previewOn = [...new Set([...(c.content_plan?.channels ?? []), ...(when?.destinations ?? c.plan?.channels ?? []).map((id) => channels.find((x) => x.id === id)?.provider)])]
    .filter((p): p is Platform => p === 'facebook' || p === 'instagram' || p === 'youtube')
  if (c.archived_at) return (
    <Sheet title={c.title || `Content ${c.id}`} eyebrow="Archived" onClose={onClose}>
      <Notice>Archived {dateShort(c.archived_at, tz)}. It is kept exactly as it was, with every revision and approval, but can't be edited or scheduled until it's restored.</Notice>
      <Prose text={last.body} />
      {can(me, 'schedule.edit') && <div><button className="btn primary" disabled={busy} onClick={async () => { if (await run(() => api.restore(c.id), 'Restored')) await refresh() }}><Icon name="history" size={18} />Restore</button></div>}
      {can(me, 'content.delete') && (wentOut
        ? <Notice>This went out to a channel or on air, so its receipts and approved versions stay for good. It can't be deleted, only kept archived.</Notice>
        : <DeleteForGood name="it" what={<>Its words, every revision and approval, anything scheduled for it, and the library files only it used are erased. The audit log keeps one line saying who deleted it. If it was never sent anywhere, nothing else is affected.</>}
            onDelete={async () => { const r = await run(() => api.deleteContent(c.id), 'Deleted for good'); if (r) { await refresh(); onClose() } }} />)}
    </Sheet>
  )
  return (
    <Sheet title={c.title || `Content ${c.id}`} eyebrow={c.kind === 'post' ? 'Post' : c.media_id ? 'Live broadcast' : 'Broadcast description'} onClose={onClose}>
      {svcEntry && <ServiceTabBar tab={tab} onTab={setTab} b={bc} />}
      {svcEntry && tab !== 'details' ? (tab === 'preflight' ? <PreflightTab entryId={svcEntry.id} b={bc} reload={reloadBc} /> : <ReceiptTab entryId={svcEntry.id} b={bc} reload={reloadBc} />) : <>
      <Path steps={steps} />
      {editing ? (
        <form className="stack" onSubmit={async (ev) => {
          ev.preventDefault()
          const vChanged = JSON.stringify(versions) !== JSON.stringify(savedVersions())
          const data = vChanged ? (() => { const d: Record<string, unknown> = { ...last.data }; if (Object.keys(versions).length) d.versions = versions; else delete d.versions; return d })() : undefined
          if (await run(() => api.edit(c.id, text, { ...(name.trim() !== c.title ? { title: name.trim() } : {}), ...(data ? { data } : {}) }), `Saved as revision ${last.rev + 1}`)) { await refresh(); setEditing(false) }
        }}>
          <Field label={service ? 'Title (on YouTube and Facebook)' : 'Title'}><input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={service ? 100 : 300} required aria-label="Title" /></Field>
          <Field label={service ? 'Description' : 'Text'}><textarea className="textarea" value={text} onChange={(e) => setText(e.target.value)} aria-label={service ? 'Description' : 'Text'} rows={6} /></Field>
          {service && <FromTranscript c={c} onTitle={setName} onDesc={setText} />}
          <AiTools text={text} setText={setText} ctx={{ content_id: c.id }} platforms={(c.content_plan?.channels ?? []) as Platform[]} />
          {c.kind === 'post' && <VersionsEditor text={text} versions={versions} setVersions={setVersions} platforms={(c.content_plan?.channels ?? []) as Platform[]} ctx={{ content_id: c.id }} />}
          {c.kind === 'post' && <PostPreview title={name} text={text} versions={versions} mediaId={last.media_id ?? c.media_id} at={when?.scheduled_at ?? c.plan?.at} platforms={previewOn} />}
          <p className="muted">Saving makes revision {last.rev + 1}. {last.approved ? 'It needs approval again; until then the approved version is what goes out.' : 'Approve it once everything looks right.'}</p>
          <div className="cluster">
            <button className="btn primary" disabled={busy || !name.trim() || (text === last.body && name.trim() === c.title && JSON.stringify(versions) === JSON.stringify(savedVersions()))}>Save</button>
            <button type="button" className="btn" onClick={() => { setText(last.body); setName(c.title); setVersions(savedVersions()); setEditing(false) }}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="stack">
          {service && <ServiceWhen c={c} airs={airs} onSchedule={onSchedule} />}
          {service ? (
            <div className="stack-s">
              <span className="spread"><span className="eyebrow">Title and description</span>{can(me, 'content.write') && <button className="btn sm" onClick={() => { setText(last.body); setName(c.title); setEditing(true) }}><Icon name="edit" size={16} />Edit</button>}</span>
              <span className="row-title">{c.title}</span>
              {last.body.trim() ? <Prose text={last.body} /> : <span className="faint">No description yet. Add one so viewers know what the service is about.</span>}
            </div>
          ) : <Prose text={last.body} />}
          {!service && <VersionsView data={last.data} />}
          {c.kind === 'post' && <PostPreview key={last.rev} title={c.title} text={last.body} versions={(last.data?.versions ?? {}) as Partial<Record<Platform, string>>} mediaId={last.media_id ?? c.media_id} at={when?.scheduled_at ?? c.plan?.at} platforms={previewOn} />}
          {c.content_plan && c.kind === 'post' && planLine(c.content_plan) && <span className="faint">Plan: {planLine(c.content_plan)}</span>}
          <AIDetails c={c} />
          {c.kind === 'post' && <LearnFromEdit c={c} />}
          {aiOf(c.revisions[0])?.part === 'clip' && <ClipPanel c={c} />}
          {service && can(me, 'content.write') && <RecordingPanel key={last.rev} c={c} />}
          {service && <CinematicPanel c={c} />}
          {service && <BlackoutsPanel c={c} />}
          {service && <IntroClosingPanel c={c} />}
          {c.kind === 'post' && <Suspense fallback={<Skeleton rows={1} height={60} />}><PostPicture c={c} /></Suspense>}
          {c.kind === 'broadcast' ? <CoverPanel c={c} /> : <LegacyThumbnailPanel c={c} />}
          {service && !onCalendar && <SeriesTag contentId={c.id} seriesId={c.series_id} />}
          <div className="cluster">
            {last.approved
              ? <Pill tone="ok">Revision {last.rev} approved</Pill>
              : <Pill tone="warn">Revision {last.rev} needs approval</Pill>}
          </div>
          {service && !last.approved && can(me, 'content.approve') && <ApproveHint c={c} airs={airs} />}
          <div className="cluster">
            {can(me, 'content.approve') && !last.approved && (
              <button className="btn primary" disabled={busy} onClick={async () => {
                const msg = service && airs?.state === 'waiting' ? `Approved. It goes on ${dateLong(airs.at, tz)}` : service && onCalendar ? 'Approved. The scheduled service uses it now' : `Revision ${last.rev} approved`
                if (await run(() => api.approve(c.id, last.rev), msg)) await refresh()
              }}><Icon name="check" size={18} />{service ? 'Approve the service' : `Approve revision ${last.rev}`}</button>
            )}
            {can(me, 'schedule.edit') && last.approved && !onCalendar && airs?.state !== 'waiting' && <button className="btn primary" onClick={onSchedule}><Icon name="calendar" size={18} />Schedule</button>}
            {can(me, 'content.write') && !service && <button className="btn" onClick={() => { setText(last.body); setName(c.title); setVersions(savedVersions()); setEditing(true) }}><Icon name="edit" size={18} />Edit with AI help</button>}
            <ShareButton target={service ? { kind: 'service', content_id: c.id } : { kind: 'post', content_id: c.id }} title={c.title || `Content ${c.id}`}
              label={service ? 'Share the whole service' : 'Share'} />
          </div>
        </div>
      )}
      {!editing && <ArchiveZone c={c} onDone={onClose} />}
      <History c={c} />
      </>}
    </Sheet>
  )
}

/** Archive: puts a post or service away (never deletes); cancels what is scheduled for it after saying so. */
export function ArchiveZone({ c, onDone }: { c: Content; onDone: () => void }) {
  const { me, entries, refresh } = useStore()
  const tz = me.org.timezone
  const [archiving, setArchiving] = useState(false)
  const { busy, run } = useDo()
  const upcoming = entries.filter((e) => e.content_id === c.id && (e.status === 'scheduled' || e.status === 'held'))
  const sending = entries.some((e) => e.content_id === c.id && e.status === 'publishing')
  const onClose = onDone
  return (<>
      {can(me, 'schedule.edit') && (
        <div className="danger-zone stack-s">
          <p className="eyebrow">Archive</p>
          {sending ? <p className="muted">It's being sent right now. You can archive it once that's done.</p>
            : archiving ? (
              <>
                {upcoming.length > 0
                  ? <Notice tone="warn">{upcoming.length === 1 ? 'Its scheduled time' : `Its ${upcoming.length} scheduled times`} ({upcoming.map((e) => `${dateShort(e.scheduled_at, tz)}, ${timeOf(e.scheduled_at, tz)}`).join('; ')}) will be cancelled{upcoming.some((e) => e.live) ? ', including a live broadcast' : ''}.</Notice>
                  : <p className="muted">Nothing is scheduled for it.</p>}
                <p className="muted">Archiving puts it away. Nothing is deleted: every revision, approval and receipt stays, and you can restore it.</p>
                <div className="cluster">
                  <button className="btn danger" disabled={busy} onClick={async () => { if (await run(() => api.archive(c.id), 'Archived')) { await refresh(); onClose() } }}>Yes, archive it</button>
                  <button className="btn" onClick={() => setArchiving(false)}>Keep it</button>
                </div>
              </>
            ) : <div><button className="btn quiet danger" onClick={() => setArchiving(true)}>Archive</button></div>}
        </div>
      )}
  </>)
}

/** Every revision, newest first, with who made it and whether it was approved. */
export function History({ c }: { c: Content }) {
  const { me } = useStore()
  const tz = me.org.timezone
  return (<>
      {c.revisions.length > 1 && (
        <div className="stack">
          <p className="eyebrow"><Icon name="history" size={14} /> History</p>
          <div className="list">
            {[...c.revisions].reverse().map((r) => (
              <div className="row" key={r.rev} style={{ alignItems: 'flex-start' }}>
                <span className="row-main">
                  <span className="spread"><span className="row-title">Revision {r.rev}</span><Pill tone={r.approved ? 'ok' : ''}>{r.approved ? 'Approved' : 'Not approved'}</Pill></span>
                  <span className="faint">{dateShort(r.created_at, tz)}, {timeOf(r.created_at, tz)} · {r.author_kind === 'addon' ? (r.author_name ?? 'an add-on') : r.author_kind === 'system' ? 'urPost (video link)' : 'a person'}{r.media_id ? ' · with video' : ''}{r.thumbnail_id ? ' · with thumbnail' : ''}</span>
                  <span className="muted" style={{ overflowWrap: 'anywhere' }}>{r.body}</span>
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
  </>)
}

/** One line on where a live service stands: on the calendar (and with which version), the weekly date it takes once
 *  approved, or not dated yet. Moving it is done on its calendar entry, so it is never scheduled a second time. */
export function ServiceWhen({ c, airs, onSchedule }: { c: Content; airs: Airs | null; onSchedule: () => void }) {
  const { me, go } = useStore()
  const tz = me.org.timezone
  const last = c.revisions[c.revisions.length - 1]
  const edit = can(me, 'schedule.edit')
  if (!airs) return null
  const at = 'at' in airs ? `${dateLong(airs.at, tz)} · ${timeOf(airs.at, tz)}` : ''
  const series = 'series' in airs && airs.series ? ` · ${airs.series}` : ''
  if (airs.state === 'scheduled' || airs.state === 'held' || airs.state === 'publishing') {
    const behind = airs.rev !== null && airs.rev < last.rev
    return (
      <div className={`notice ${airs.state === 'held' ? 'warn' : 'ok'}`} role="status">
        <Icon name="calendar" size={18} />
        <div className="stack-s">
          <strong>{airs.state === 'held' ? 'Held: pick a new time' : airs.state === 'publishing' ? 'On air now' : 'On the calendar'}</strong>
          <span>{at}{series}</span>
          {behind && <span>It airs revision {airs.rev}, the last one approved. {last.approved ? '' : `Approve revision ${last.rev} and the service uses your latest changes.`}</span>}
          {edit && airs.state !== 'publishing' && <span><button className="btn sm" onClick={() => go('calendar', { entry: airs.entry_id })}>{airs.state === 'held' ? 'Pick a new time' : 'Change date or channels'}</button></span>}
        </div>
      </div>
    )
  }
  if (airs.state === 'aired') {
    const ok = airs.status === 'published' || airs.status === 'partial'
    return (
      <div className={`notice ${ok ? 'ok' : 'warn'}`} role="status">
        <Icon name="calendar" size={18} />
        <div className="stack-s">
          <strong>{airs.status === 'published' ? 'Aired' : airs.status === 'partial' ? 'Aired on some channels' : "Didn't go out"}</strong>
          <span>{at}{series}{airs.rev !== null ? ` · revision ${airs.rev}` : ''}</span>
          <span><button className="btn sm" onClick={() => go('calendar', { entry: airs.entry_id })}>See what happened</button></span>
        </div>
      </div>
    )
  }
  if (airs.state === 'waiting') return (
    <div className="notice" role="status">
      <Icon name="calendar" size={18} />
      <div className="stack-s">
        <strong>{last.approved ? 'Taking its date' : 'Goes on air once approved'}</strong>
        <span>{at}{series}</span>
        {airs.paused && <span>That schedule is paused, so nothing is put on the calendar until it is resumed.</span>}
      </div>
    </div>
  )
  if (airs.state === 'no_date') return <Notice>Meant for {airs.series}, but it has no open date. Open a date under Services › Schedules, or schedule it by hand once approved.</Notice>
  return (
    <div className="notice" role="status">
      <Icon name="calendar" size={18} />
      <div className="stack-s">
        <span>Not on the calendar yet. {last.approved ? 'Choose a day, time and channels.' : 'Choose a weekly service below, or schedule it after approval.'}</span>
        {edit && last.approved && <span><button className="btn sm primary" onClick={onSchedule}>Schedule</button></span>}
      </div>
    </div>
  )
}

/** Before approving a service: what is still missing, so one approval covers everything instead of approving again. */
export function ApproveHint({ c, airs }: { c: Content; airs: Airs | null }) {
  const last = c.revisions[c.revisions.length - 1]
  const missing = [!last.body.trim() && 'a description', !last.thumbnail_id && 'a thumbnail'].filter(Boolean) as string[]
  return (
    <p className="muted">
      {missing.length ? `Still missing ${missing.join(' and ')}. Add ${missing.length > 1 ? 'them' : 'it'} first and you approve once; changing anything after approval means approving again. ` : 'Approving covers this title, description, video and thumbnail. '}
      {airs?.state === 'none' ? 'After approval, pick the day and time.' : ''}
    </p>
  )
}

/** What the AI drafts add-on kept beside a draft: the moment a clip comes from, or the other title ideas. */
function TeachVoice({ c }: { c: Content }) {
  const { go } = useStore()
  const toast = useToast()
  const last = c.revisions[c.revisions.length - 1]
  const [platform, setPlatform] = useState('facebook')
  const { busy, run } = useDo()
  const edited = c.revisions.length > 1 && c.revisions[0].author_kind === 'addon'
  return (
    <div className="stack-s">
      <span className="row-title">{edited ? 'You changed this draft. Teach the voice?' : 'Sounds like us?'}</span>
      <span className="faint">Adds {edited ? 'your version' : 'these words'} as an example in a brand voice draft. It changes nothing until an Admin approves that version.</span>
      <div className="cluster">
        <select className="select" aria-label="Where it is for" value={platform} onChange={(e) => setPlatform(e.target.value)}><option value="facebook">Facebook</option><option value="instagram">Instagram</option><option value="youtube">YouTube</option></select>
        <button className="btn sm" disabled={busy} onClick={async () => {
          const r = await run(() => api.teachVoice(last.body, platform))
          if (r === 'already') toast('That is already an example')
          else if (r) toast('Added to the brand voice draft')
        }}>Add as an example</button>
        <button className="btn sm quiet" onClick={() => go('brand')}>Open Brand voice</button>
      </div>
    </div>
  )
}

export function AIDetails({ c }: { c: Content }) {
  const { me, channels } = useStore()
  const mayTeach = can(me, 'brand.write')
  const ai = aiOf(c.revisions[0])
  if (!ai) return null
  const first = c.revisions[0]
  const plan = c.plan?.at ? c.plan : null
  return (
    <div className="ai-box stack-s">
      {plan && <Notice>The post plan suggests {dateShort(plan.at!, me.org.timezone)}, {timeOf(plan.at!, me.org.timezone)}{plan.channels.length ? ` on ${plan.channels.map((id) => channels.find((x) => x.id === id)?.name ?? `channel ${id}`).join(' and ')}` : ''}. It is only a suggestion; nothing goes out until an Admin approves it and it is scheduled.</Notice>}
      <span className="eyebrow"><Icon name="spark" size={14} /> {first.author_name ?? 'AI drafts'} wrote the first draft</span>
      {ai.part === 'clip' && (
        <>
          <span className="row-title">Clip from {mmss(ai.start ?? 0)} to {mmss(ai.end ?? 0)}</span>
          {ai.quote && <blockquote className="quote">“{ai.quote}”</blockquote>}
        </>
      )}
      {ai.part === 'quote' && ai.quote && (
        <>
          <span className="row-title">Said at {mmss(ai.start ?? 0)}</span>
          <blockquote className="quote">“{ai.quote}”</blockquote>
        </>
      )}
      {ai.part === 'reminder' && <span className="faint">{ai.next_service ? `Invites people to ${ai.next_service.words}.` : 'No service was coming up when it was written, so check the day and time in it.'}</span>}
      {ai.part === 'video' && (ai.title_options?.length ?? 0) > 0 && (
        <>
          <span className="row-title">Other title ideas</span>
          <ul className="ideas">{ai.title_options!.map((t) => <li key={t}>{t}</li>)}</ul>
        </>
      )}
      {ai.part === 'article' && <ArticleChecks ai={ai} />}
      {(ai.notes ?? []).map((n) => <span key={n} className="faint">{n}.</span>)}
      {mayTeach && ai.part !== 'video' && <TeachVoice c={c} />}
      <NotLikeUs c={c} />
    </div>
  )
}

const CHECK_MARK: Record<ArticleCheck['status'], string> = { pass: 'Done', flag: 'Needs a look', person: 'For you', wait: 'Waiting for the video' }

/** The article's publication checklist and the things to check. Nothing here is a tick a machine gave on a person's behalf. */
function ArticleChecks({ ai }: { ai: NonNullable<ReturnType<typeof aiOf>> }) {
  const list = ai.checklist ?? []
  const meta = ai.article
  return (
    <>
      {meta && <span className="faint">{[meta.service_type, meta.speaker, meta.service_date].filter(Boolean).join(' · ') || 'Speaker and date not set'} · {meta.words} words · {meta.video ? 'video linked' : 'video not linked yet'}</span>}
      {(ai.flags?.length ?? 0) > 0 && (
        <>
          <span className="row-title">To review before approving</span>
          <ul className="ideas">{ai.flags!.map((f) => <li key={f}>{f}</li>)}</ul>
        </>
      )}
      <span className="row-title">Before you approve</span>
      <ul className="checks">
        {list.map((k) => (
          <li key={k.text} className={`ai-check ${k.status}`}>
            <span>{k.text}</span>
            <span className="faint"> {CHECK_MARK[k.status]}{k.detail ? ` · ${k.detail}` : ''}</span>
          </li>
        ))}
      </ul>
    </>
  )
}

const FORMATS: { key: ClipCut['format']; label: string }[] = [{ key: 'vertical', label: 'Vertical' }, { key: 'square', label: 'Square' }, { key: 'landscape', label: 'Landscape' }]
const RATIO: Record<ClipCut['format'], string> = { vertical: '9 / 16', square: '1 / 1', landscape: '16 / 9' }

/** "1:05" or "65" to seconds; null when it can't be read. */
function seconds(t: string): number | null {
  const m = t.trim().match(/^(?:(\d+):)?(\d+(?:\.\d+)?)$/)
  return m ? Number(m[1] ?? 0) * 60 + Number(m[2]) : null
}

/** How the service begins and ends on air: keep the recording's own intro or play the church's intro slot and start
 *  where the message begins (never cutting the first words), and whether the closing follows. No revision, no re-render. */
export function IntroClosingPanel({ c }: { c: Content }) {
  const { me, go } = useStore()
  const st = useLoad(() => api.serviceProgram(c.id))
  const { busy, run } = useDo()
  const [startText, setStartText] = useState<string | null>(null)
  const player = useRef<HTMLVideoElement>(null)
  const v = st.data
  if (!v || !v.possible) return null
  if (!v.slots.intro && !v.slots.closing && v.choice.intro === 'own') {
    return can(me, 'library.settings') ? (
      <div className="stack-s" data-testid="program-panel">
        <span className="eyebrow">Intro and closing</span>
        <span className="faint">This service plays its recording as it is. Add your own intro video or closing slide in Settings and every live service can use them.</span>
        <div><button className="btn sm" onClick={() => go('program')}>Set them up</button></div>
      </div>
    ) : null
  }
  const edit = v.can_edit && !v.on_air
  const save = (b: Parameters<typeof api.saveServiceProgram>[1], msg: string) =>
    run(async () => { await api.saveServiceProgram(c.id, b); await st.reload(); return true }, msg)
  const slot = v.choice.intro === 'slot'
  const start = startText !== null ? seconds(startText) : v.choice.start_s ?? v.suggest.at
  const shownStart = start ?? 0
  const skipped = v.lines.filter((l) => l.end <= shownStart + 0.05)
  const cut = v.lines.find((l) => l.start < shownStart - 0.05 && l.end > shownStart + 0.05)
  const after = v.lines.filter((l) => l.start >= shownStart - 0.05).slice(0, 3)
  const order = v.parts.map((p) => p.role === 'main'
    ? `${v.cinematic ? 'Cinematic study' : 'Service'}${p.inpoint > 0 ? ` from ${clock(p.inpoint)}` : ''} (${clock(p.seconds)})`
    : `${p.role === 'intro' ? 'Intro' : 'Closing'} (${clock(p.seconds)}${p.ready ? '' : ', prepared before it airs'})`)
  const startOk = startText === null || (seconds(startText) !== null && seconds(startText)! >= 0 && seconds(startText)! < v.duration - 1)
  return (
    <div className="stack-s" data-testid="program-panel">
      <span className="eyebrow">Intro and closing</span>
      {v.on_air && <Notice>On air now with the order it started with. Changes here apply to the next time it airs.</Notice>}
      <div className="inset stack-s">
        <span className="faint">On air, in order</span>
        <span className="row-title" style={{ overflowWrap: 'anywhere' }}>{order.join('  →  ')}</span>
        <span className="faint">{clock(v.total)} in all</span>
      </div>
      <div className="list">
        <label className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
          <input type="radio" name={`intro-${c.id}`} style={RADIO} checked={!slot} disabled={!edit || busy}
            onChange={() => void save({ intro: 'own' }, 'Keeps the intro in the recording')} />
          <span className="row-main"><span className="row-title">Keep the intro already in the recording</span><span className="faint">Nothing is cut, and the intro from Settings isn't played, so there is only ever one intro.</span></span>
        </label>
        <label className="row" style={{ cursor: edit && v.slots.intro ? 'pointer' : 'default', alignItems: 'flex-start' }}>
          <input type="radio" name={`intro-${c.id}`} style={RADIO} checked={slot} disabled={!edit || busy || (!v.slots.intro && !slot)}
            onChange={() => void save({ intro: 'slot' }, 'Uses the intro from Settings')} />
          <span className="row-main"><span className="row-title">Replace it with the intro from Settings</span>
            <span className="faint">{v.slots.intro ? 'Your intro plays, then the service starts where the message begins.' : 'No intro is set yet in Settings › Intro and closing.'}</span></span>
        </label>
      </div>
      {slot && (
        <div className="stack-s">
          <span className="row-title">Where the service starts</span>
          <span className="faint">
            {v.suggest.at !== null
              ? `Suggested ${clock(v.suggest.at)}: ${v.suggest.how === 'picture' ? 'where the recording\'s own intro ends, found in the picture' : 'a second before the first words in the transcript'}.`
              : 'No transcript yet, so there is no suggestion. Until a start is set, the recording plays from its first second (two intros rather than a cut message).'}
            {v.start > 0 && ` It cuts at ${clock(v.start)}, the clean cut at or just before the start, so no words are lost.`}
          </span>
          <div className="clip-frame" style={{ aspectRatio: '16 / 9', width: '100%', maxWidth: 520 }}>
            <video ref={player} src={`/api/library/${v.video_id}/file?inline=true#t=${shownStart}`} controls playsInline preload="metadata" />
          </div>
          <span className="cluster" style={{ gap: 8, alignItems: 'center' }}>
            <input className="input" style={{ width: 110 }} inputMode="decimal" aria-label="Start time (minutes:seconds)" placeholder="m:ss"
              value={startText ?? (start !== null ? clock(start) : '')} disabled={!edit || busy} onChange={(e) => setStartText(e.target.value)} />
            <button className="btn sm" type="button" onClick={() => { if (player.current) { player.current.currentTime = shownStart; void player.current.play().catch(() => undefined) } }}>
              <Icon name="video" size={16} />Play from here</button>
            {edit && <button className="btn sm" type="button" disabled={busy} onClick={() => setStartText(clock(player.current?.currentTime ?? 0))}>Use the player's time</button>}
            {edit && <button className="btn sm primary" disabled={busy || startText === null || !startOk}
              onClick={async () => { if (await save({ start_s: seconds(startText ?? '') }, 'Start saved')) setStartText(null) }}>Save start</button>}
            {edit && v.choice.start_s !== null && v.suggest.at !== null && <button className="btn sm quiet" disabled={busy}
              onClick={async () => { if (await save({ start_s: null }, 'Back to the suggested start')) setStartText(null) }}>Use the suggestion</button>}
          </span>
          {!startOk && <span className="bad-ink">Type a time inside the recording, like 1:32.</span>}
          {cut && <Notice tone="warn">This start is in the middle of “{cut.text}” ({clock(cut.start)}). Move it back to {clock(cut.start)} so those words aren't cut.</Notice>}
          {v.lines.length > 0 && (
            <div className="stack-s">
              {skipped.length > 0 && (
                <details><summary className="faint">Skipped before the start ({skipped.length} {skipped.length === 1 ? 'line' : 'lines'})</summary>
                  <ul className="muted bullets top">{skipped.slice(-6).map((l, i) => <li key={i}>{clock(l.start)} {l.text}</li>)}</ul>
                </details>
              )}
              {after.length > 0 && (
                <div className="stack-s">
                  <span className="faint">First words after it</span>
                  <ul className="muted bullets">{after.map((l, i) => <li key={i}><span className="num">{clock(l.start)}</span> “{l.text}”</li>)}</ul>
                </div>
              )}
            </div>
          )}
        </div>
      )}
      <label className="row" style={{ cursor: edit && v.slots.closing ? 'pointer' : 'default', alignItems: 'flex-start' }}>
        <input type="checkbox" style={RADIO} checked={v.choice.closing && v.slots.closing} disabled={!edit || busy || !v.slots.closing}
          onChange={(e) => void save({ closing: e.target.checked }, e.target.checked ? 'The closing plays after the service' : 'No closing for this service')} />
        <span className="row-main"><span className="row-title">Play the closing after the service</span>
          <span className="faint">{v.slots.closing ? 'Your closing slide or video, after the last second of the service.' : 'No closing is set yet in Settings › Intro and closing.'}</span></span>
      </label>
      {v.notes.length > 0 && <ul className="faint bullets">{v.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
      <span className="faint">
        {v.choice.own ? 'Set for this service.' : `Follows the church's choice for new services (${v.default === 'own' ? 'keep the recording\'s intro' : 'use the intro from Settings'}).`}
        {' '}This changes no revision and needs no approval: the service video itself is untouched.
        {can(me, 'library.settings') && <> <button className="btn sm quiet" onClick={() => go('program')}>Settings</button></>}
      </span>
    </div>
  )
}

const RADIO = { width: 20, height: 20, marginTop: 2, accentColor: 'var(--brand)' } as const

/** The clip's video: the one the latest revision carries (what gets approved and posted), and the cut to make another. */
/** The service's cinematic version: make one, follow it, watch it, and choose which video the service airs. */
export function CinematicPanel({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const st = useLoad(() => api.cinematic(c.id))
  const { busy, run } = useDo()
  const last = c.revisions[c.revisions.length - 1]
  const v = st.data
  const job = v?.transcribe_job ?? v?.proofread_job ?? v?.job ?? null
  const working = !!job && (job.status === 'queued' || job.status === 'leased')
  const reload = st.reload
  useEffect(() => {  // follow the transcript and the render, then pick up the revision it makes
    if (!working) return
    const t = window.setInterval(() => { void reload(); void refresh() }, 5000)
    return () => window.clearInterval(t)
  }, [working, reload, refresh])
  if (!v || !v.possible) return null
  const info = (last.data as { cinematic?: CinematicInfo } | null)?.cinematic
  const using = v.using ?? null
  const newest = v.versions?.[v.versions.length - 1]
  const may = can(me, 'jobs.create'), write = can(me, 'content.write')
  const review = v.review ?? null
  if (!v.addon && !v.versions?.length && !v.sound_only) return null
  return (
    <div className="stack-s" data-testid="cinematic-panel">
      <span className="eyebrow">Cinematic version</span>
      {v.sound_only && !using && <Notice tone="warn">This is a sound recording, so it can't go live as it is. Make its cinematic version and approve that, and the service airs as that video.</Notice>}
      {using ? (
        <>
          <div className="clip-frame" style={{ aspectRatio: '16 / 9', width: '100%', maxWidth: '100%' }}>
            <video key={using} src={`/api/library/${using}/file`} poster={info?.poster_id ? `/api/library/${info.poster_id}/file` : undefined} controls playsInline preload="metadata" />
          </div>
          <span className="faint">
            The service airs this video{last.approved ? '' : ' once revision ' + last.rev + ' is approved'}.
            {info?.shown && ` On screen: ${info.shown.centre} scripture and key lines, ${info.shown.notes} study notes, ${info.shown.parts} parts.`}
            {info?.sync && (info.sync.ok ? ' Timing check passed.' : ' Timing check found problems.')}
            {info && !info.model && ' No AI key was set, so only the scripture it heard is shown.'}
            {info?.intro && (info.intro.end > 0 ? ` The recording's own intro plays for the first ${clock(info.intro.end)}.` : '')}
            {info?.title && (info.title.said_at != null ? ` The title “${info.title.text}” comes up at ${clock(info.title.said_at)}, when it is said.` : ` The title “${info.title.text}” wasn't found in the transcript, so it is shown after the intro.`)}
          </span>
          {!!info?.dropped?.length && (
            <details><summary className="faint">Left out ({info.dropped.length})</summary>
              <ul className="muted bullets top">{info.dropped.map((d, i) => <li key={i}>{d[0]}: “{d[1]}” ({d[2]})</li>)}</ul>
            </details>
          )}
        </>
      ) : newest ? <span className="faint">A cinematic version was made, but this service airs its original recording.</span>
        : <span className="faint">The teacher's voice with each scripture on screen as it is read, key lines and study notes, in your colours. It comes back as a new revision for an Admin to approve.</span>}
      {job && (working || job.status === 'failed') && (
        working ? <JobStatus job={job} what={job.kind === 'transcribe' ? 'transcribed' : job.kind === 'proofread' ? 'checked' : 'made'} verb={job.kind === 'transcribe' ? 'Transcribing first' : job.kind === 'proofread' ? 'Checking the transcript' : 'Making the cinematic version'} />
          : <Notice tone="bad">The last try didn't work{job.error ? `: ${job.error}` : ''}.</Notice>
      )}
      {review && review.status === 'open' && !working && (
        <div className="stack-s">
          <span className="eyebrow">Check the transcript</span>
          <TranscriptCheck key={review.id} review={review} recordingId={v.recording_id!} canSave={can(me, 'library.write')} canTeach={can(me, 'brand.write')}
            onSaved={async () => { await reload(); await refresh() }} />
        </div>
      )}
      {review && review.status !== 'open' && <ReviewDone review={review} />}
      <div className="cluster" style={{ flexWrap: 'wrap' }}>
        {may && v.addon && !working && review?.status !== 'open' && <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.makeCinematic(c.id); await reload() }, v.transcript?.words ? v.check && v.proofread_addon && review?.status !== 'saved' && review?.status !== 'clean' ? 'Checking the transcript first' : 'The cinematic version is on its way' : 'Transcribing first, then the cinematic version')}>
          <Icon name="video" size={16} />{newest ? 'Make it again' : 'Make the cinematic version'}</button>}
        {write && using && <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.useCinematic(c.id, null); await refresh(); await reload() }, `Saved as revision ${last.rev + 1}: the original recording`)}>Air the original recording</button>}
        {write && !using && newest && <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.useCinematic(c.id, newest.id); await refresh(); await reload() }, `Saved as revision ${last.rev + 1}: the cinematic version`)}>Air the cinematic version</button>}
      </div>
      {!v.addon && <span className="faint">Turn on Cinematic Bible study in Settings › Add-ons to make a new one.</span>}
      {v.auto && !newest && !working && <span className="faint">This service's type is set to get one by itself once its transcript is ready.</span>}
    </div>
  )
}

function ClipPanel({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const ai = aiOf(c.revisions[0])!
  const last = c.revisions[c.revisions.length - 1]
  const cut = clipOf(last)
  const kinds = useLoad(() => api.jobKinds())
  const jobs = useLoad(() => api.jobs())
  const job = (jobs.data ?? []).find((j) => j.kind === 'clip' && j.subject.content_id === c.id)
  const working = !!job && (job.status === 'queued' || job.status === 'leased')
  const [fmt, setFmt] = useState<ClipCut['format']>(cut?.format ?? 'vertical')
  const [captions, setCaptions] = useState(cut?.captions ?? true)
  const [from, setFrom] = useState(mmss(cut?.start ?? ai.start ?? 0))
  const [to, setTo] = useState(mmss(cut?.end ?? ai.end ?? 0))
  const [open, setOpen] = useState(!last.media_id)
  const { busy, run } = useDo()
  const s = seconds(from), e = seconds(to)
  const len = s !== null && e !== null ? e - s : null
  const bad = len === null ? 'Write times like 1:05' : len < 5 ? 'A clip needs at least 5 seconds' : len > 180 ? 'Keep clips under 3 minutes' : ''
  const may = can(me, 'jobs.create'), on = (kinds.data ?? []).includes('clip')

  const reloadJobs = jobs.reload
  useEffect(() => {  // follow the render, then pick up the revision it makes
    if (!working) return
    const t = window.setInterval(() => { void reloadJobs(); void refresh() }, 4000)
    return () => window.clearInterval(t)
  }, [working, reloadJobs, refresh])

  return (
    <div className="clip-panel stack-s">
      {last.media_id ? (
        <div className="clip-frame" style={{ aspectRatio: RATIO[cut?.format ?? 'vertical'] }}>
          <video key={last.media_id} src={`/api/library/${last.media_id}/file`} poster={cut?.poster_id ? `/api/library/${cut.poster_id}/file` : undefined} controls playsInline preload="metadata" />
        </div>
      ) : null}
      {last.media_id && cut && (
        <span className="faint">{FORMATS.find((f) => f.key === cut.format)?.label} · {mmss(cut.start)} to {mmss(cut.end)}{cut.captions ? ' · captions' : ''} · part of revision {last.rev}{last.approved ? ', approved' : ', approve it to post this video'}</span>
      )}
      {working ? (
        <div className="cluster"><Pill tone="gold">{job!.status === 'leased' ? `Making the video ${Math.round(job!.progress * 100)}%` : 'Waiting to make the video'}</Pill></div>
      ) : job?.status === 'failed' ? <Notice tone="bad">The last cut didn't work{job.error ? `: ${job.error}` : ''}.</Notice> : null}
      {may && !working && (open ? (
        <div className="stack-s">
          <div className="two">
            <Field label="Starts at"><input className="input" inputMode="decimal" value={from} onChange={(x) => setFrom(x.target.value)} /></Field>
            <Field label="Ends at"><input className="input" inputMode="decimal" value={to} onChange={(x) => setTo(x.target.value)} /></Field>
          </div>
          <div><div className="seg" role="group" aria-label="Shape">
            {FORMATS.map((f) => <button key={f.key} type="button" aria-pressed={fmt === f.key} onClick={() => setFmt(f.key)}>{f.label}</button>)}
          </div></div>
          <label className="check"><input type="checkbox" checked={captions} onChange={() => setCaptions(!captions)} />Captions from the transcript</label>
          {!on && <span className="faint">Turn on Clips in Add-ons to make the video.</span>}
          {on && bad && <span className="faint">{bad}.</span>}
          <div className="cluster">
            <button className="btn primary" disabled={busy || !on || !!bad} onClick={() => void run(async () => {
              await api.makeClip(c.id, { start: s!, end: e!, format: fmt, captions }); await jobs.reload(); setOpen(false)
            }, 'Making the video')}><Icon name="video" size={18} />{last.media_id ? 'Make it again' : 'Make the video'}</button>
            {last.media_id && <button className="btn" onClick={() => setOpen(false)}>Cancel</button>}
          </div>
          <span className="faint">The video comes back as a new revision of this post, for approval.{len !== null && !bad ? ` ${Math.round(len)} seconds.` : ''}</span>
        </div>
      ) : last.media_id ? <div><button className="btn sm" onClick={() => setOpen(true)}><Icon name="edit" size={16} />Change the cut</button></div> : null)}
    </div>
  )
}

/** The picture YouTube shows before play. It belongs to the revision, so choosing one needs approval again. */
function LegacyThumbnailPanel({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const last = c.revisions[c.revisions.length - 1]
  const lib = useLoad(() => api.library())
  const designs = useLoad(() => api.designs())
  const [choosing, setChoosing] = useState(false)
  const [studio, setStudio] = useState(false)
  const [builder, setBuilder] = useState(false)
  const made = useRef<number | null>(null)
  const { busy, run } = useDo()
  const media = (lib.data ?? []).find((m) => m.id === (last.media_id ?? c.media_id))
  const video = c.kind === 'broadcast' || !!last.media_id || (!!media && (media.kind === 'recording' || media.content_type.startsWith('video/')))
  if (!video || lib.data === null) return null
  const may = can(me, 'content.write')
  const pick = async (id: number | null) => {
    const r = await run(() => api.edit(c.id, last.body, { thumbnail_id: id }), id ? `Thumbnail set in revision ${last.rev + 1}, ready to approve` : `Thumbnail removed in revision ${last.rev + 1}`)
    if (r) { await refresh(); setChoosing(false) }
  }
  const designed = (designs.data ?? []).filter((d) => d.media_id)
  const others = lib.data.filter((m) => !m.design_id && (m.content_type === 'image/jpeg' || m.content_type === 'image/png'))
  const title = (id: number) => designed.find((d) => d.media_id === id)?.name ?? lib.data?.find((m) => m.id === id)?.title ?? 'Picture'
  return (
    <div className="thumb-panel">
      <div className="spread"><span className="eyebrow" style={{ margin: 0 }}><Icon name="image" size={14} /> Thumbnail</span>
        {last.thumbnail_id && <span className="faint clip">{title(last.thumbnail_id)}</span>}</div>
      <button className="thumb-now" disabled={!may} onClick={() => setChoosing(!choosing)} aria-label="Choose a thumbnail">
        {last.thumbnail_id ? <img src={`/api/library/${last.thumbnail_id}/file`} alt="" /> : <span>No thumbnail chosen.<br />YouTube picks a frame.</span>}
      </button>
      {may && !choosing && (
        <div className="cluster">
          <button className="btn sm" onClick={() => setChoosing(true)}><Icon name="image" size={16} />{last.thumbnail_id ? 'Change' : 'Choose a thumbnail'}</button>
          {thumbnailBuilderAvailable && can(me, 'library.write') && <button className="btn sm" disabled={busy} onClick={() => setBuilder(true)}>Build thumbnail</button>}
          {last.thumbnail_id && <button className="btn sm quiet" disabled={busy} onClick={() => void pick(null)}>Remove</button>}
        </div>
      )}
      {choosing && (
        <div className="stack-s">
          <div className="pick-grid">
            <button className="pick" onClick={() => { made.current = null; setStudio(true) }}>
              <span className="thumb-now" style={{ width: '100%', background: 'var(--gold-soft)', color: 'var(--gold-ink)', border: 0 }}><Icon name="brush" size={26} /></span>
              <span className="clip faint">Design a new one</span>
            </button>
            {[...designed.map((d) => ({ id: d.media_id!, name: d.name })), ...others.map((m) => ({ id: m.id, name: m.title }))].map((p) => (
              <button key={p.id} className="pick" aria-pressed={p.id === last.thumbnail_id} disabled={busy} onClick={() => void pick(p.id)}>
                <img src={`/api/library/${p.id}/file`} alt="" loading="lazy" />
                <span className="clip faint">{p.name}</span>
              </button>
            ))}
          </div>
          <div className="cluster"><button className="btn sm" onClick={() => setChoosing(false)}>Cancel</button></div>
        </div>
      )}
      <span className="faint">Shown on YouTube before play. A new thumbnail makes a new revision that needs approval.</span>
      {builder && <ThumbnailStudio title={c.title} seriesId={c.series_id} contentId={c.id} mediaId={last.media_id ?? c.media_id}
        onClose={() => { setBuilder(false); void designs.reload(); void lib.reload() }}
        onAttach={async (id) => {
          try { await api.setCovers(c.id, { expected_rev: last.rev, upcoming_mode: 'custom', upcoming_thumbnail_id: id }) }
          catch (e) {
            if (!(e instanceof ApiError) || e.status !== 409) throw e
            await refresh()
            throw new Error('The draft changed. The latest draft was loaded; choose Use saved image to apply your thumbnail to it.')
          }
          await refresh()
        }} />}
      {studio && (
        <Suspense fallback={<div className="studio"><Skeleton rows={2} height={200} /></div>}>
          <Designer preset="youtube" onSaved={(d) => { made.current = d.media_id }} onClose={() => {
            setStudio(false)
            void designs.reload()
            void lib.reload()
            if (made.current) void pick(made.current)
          }} />
        </Suspense>
      )}
    </div>
  )
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

function NewSheet({ onClose, onSaved }: { onClose: () => void; onSaved: (c: Content) => void }) {
  const { channels } = useStore()
  const media = useLoad(() => api.library())
  const settings = useLoad(() => api.thumbnailSettings())
  const [useDefault, setUseDefault] = useState(true)
  const [conflict, setConflict] = useState('')
  const [f, setF] = useState({ kind: 'post', title: '', body: '', media_id: '' })
  // The post's plan (goal, dates, platforms). Platforms start as the ones this church has connected.
  const connected = PLATFORMS.filter((p) => channels.some((c) => c.provider === p && c.status !== 'removed'))
  const [plan, setPlan] = useState<PlanBody>({ goal: 'other', starts_on: null, ends_on: null, channels: connected })
  const [versions, setVersions] = useState<Partial<Record<Platform, string>>>({})
  const { busy, run } = useDo()
  const post = f.kind === 'post'
  const platforms = (plan.channels ?? []) as Platform[]
  const ctx = { plan, media_id: f.media_id ? Number(f.media_id) : null }
  const tooLong = (Object.entries(versions) as [Platform, string][]).some(([p, v]) => v.length > PLATFORM_LIMIT[p])
  return (
    <Sheet title={post ? 'New post' : 'New content'} eyebrow="Draft" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        const c = await run(async () => {
          try {
            return await api.createContent({
              ...f, media_id: f.media_id ? Number(f.media_id) : null,
              ...(post ? { plan, ...(Object.keys(versions).length ? { data: { versions } } : {}) } : {}),
              ...(f.kind === 'broadcast' && useDefault && settings.data?.upcoming_thumbnail_id && !settings.error ? { thumbnail_default_version: settings.data.version } : {}),
            })
          }
          catch (e) {
            if (e instanceof ApiError && e.status === 409 && useDefault) { setUseDefault(false); await settings.reload(); setConflict('The workspace default changed. Review it and choose again before saving.') }
            throw e
          }
        }, 'Draft saved. An Admin approves it before it goes out')
        if (c) onSaved(c)
      }}>
        <Field label="Type"><select className="select" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="post">Post</option><option value="broadcast">Live broadcast (plays a recording)</option></select></Field>
        {post && <PlanFields plan={plan} setPlan={setPlan} />}
        {post && <AiWrite ctx={ctx} platforms={platforms} onUse={(t) => setF({ ...f, body: t, title: f.title || firstWords(t) })} />}
        <Field label="Title"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required aria-label="Title" /></Field>
        <Field label="Text"><textarea className="textarea" rows={post ? 7 : 4} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} required aria-label="Text" /></Field>
        {post && <AiTools text={f.body} setText={(t) => setF({ ...f, body: t })} ctx={ctx} platforms={platforms} />}
        <Field label={f.kind === 'broadcast' ? 'Recording to play live' : 'Picture or video (optional)'}><select className="select" value={f.media_id} required={f.kind === 'broadcast'} onChange={(e) => setF({ ...f, media_id: e.target.value })}>
          <option value="">{f.kind === 'broadcast' ? 'Choose a recording…' : 'None'}</option>{(media.data ?? []).filter((m) => f.kind !== 'broadcast' || m.kind === 'recording').map((m) => <option key={m.id} value={m.id}>{m.title}</option>)}</select></Field>
        {post && <VersionsEditor text={f.body} versions={versions} setVersions={setVersions} platforms={platforms} ctx={ctx} />}
        {f.kind === 'broadcast' && <div className="thumb-panel stack-s">
          <span className="eyebrow">Workspace upcoming cover</span>
          {settings.error ? <p className="muted">Workspace default unavailable. You can save without it.</p> : !settings.data ? <p className="muted">Loading workspace default…</p> : settings.data.upcoming_thumbnail_id ? <>
            <div className="thumb-now"><img src={`/api/library/${settings.data.upcoming_thumbnail_id}/file`} alt="Workspace default cover" /></div>
            <label className="check"><input type="checkbox" checked={useDefault} onChange={e => { setUseDefault(e.target.checked); setConflict('') }} />Use this default (version {settings.data.version}) for this draft</label>
          </> : <p className="muted">No workspace default is set (version {settings.data.version}).</p>}
          {conflict && <Notice tone="warn">{conflict}</Notice>}
        </div>}
        {post && <p className="faint">Saving makes a draft. Nothing is posted until an Admin approves these exact words and it is scheduled.</p>}
        <button className="btn primary block" disabled={busy || tooLong || (f.kind === 'broadcast' && !settings.data && !settings.error)}>Save draft</button>
      </form>
    </Sheet>
  )
}

/** A title from the first words of a post, for when the AI wrote the words and no title was typed yet. */
function firstWords(t: string): string {
  const line = (t.split('\n').map((x) => x.trim()).find((x) => x && !x.startsWith('#')) ?? '').split(/[.!?:](\s|$)/)[0]
  const words = line.replace(/[^\p{L}\p{N}'’ -]/gu, '').split(/\s+/).filter(Boolean).slice(0, 7).join(' ')
  return words.length > 60 ? words.slice(0, 60) : words
}
