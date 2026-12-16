import { PortraitCrop } from './PortraitCrop'
import { TeamWork } from '../workspace/Team'
import { readDraft, useAutosave, type Snapshot } from '../workspace/Autosave'
import { ReviewSheet } from './Review'
import { EntrySheet } from './Calendar'
import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { aiOf, ApiError, api, can, clipOf, plainJobError, type Airs, type PlanBody, type Platform, type ArticleCheck, type CinematicInfo, type ClipCut, type Entry, type Content } from '../api'
import { deliveryStage, deliverySummary, entriesByContent, entryFor, previousEntry, STAGE_LABEL, STAGE_TONE, stageOf, useStore } from '../store'
import { dateLong, dateShort, Empty, Field, Glyph, Icon, DeleteAll, DeleteForGood, Notice, PageHead, Prose, Path, Pill, Sheet, Skeleton, Tabs, timeOf, useDo, useLoad, useToast } from '../ui'
import { CoverPanel, ThumbnailStudio, thumbnailBuilderAvailable } from './CoverPanel'
import { Designer, JobStatus } from './Library'
import { Board, MakePostsSheet, WritingNow } from './Board'
import { ShareButton } from './Share'
import { SeriesTag } from './Services'
import { ReviewDone, TranscriptCheck } from './TranscriptCheck'
import { AiTools, AiWrite, PLATFORMS, PLATFORM_LIMIT, PlanFields, VersionsEditor, VersionsView, planLine } from './PostAI'
import { PostPreview } from './PostPreview'
import { LinkedWords } from './PreparedWords'
import { FromTranscript } from './FromTranscript'
import { PreflightTab, ReceiptTab, ServiceTabBar, serviceEntry, useBroadcast, type SvcTab } from './ServiceTabs'
import { LearnFromEdit, NotLikeUs } from './LearnVoice'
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
  const [revise, setRevise] = useState<Entry>()
  const [creating, setCreating] = useState(false)
  const [making, setMaking] = useState<boolean | number>(false)
  const [view, setView] = useState<View>(() => { try { return localStorage.getItem('urpost.postsView') === 'list' ? 'list' : 'board' } catch { return 'board' } })
  const pick = (v: View) => { setView(v); try { localStorage.setItem('urpost.postsView', v) } catch { /* a remembered view is a convenience only */ } }
  const tz = me.org.timezone

  // A live service has its own page; posts open in their sheet.
  const openItem = (id: number) => { const c = content.find((x) => x.id === id); if (c && c.kind === 'broadcast' && c.media_id) go('service', { content: id }); else setSelected(id) }
  useEffect(() => {
    if (open?.content) {
      setRevise(open.sub === 'revise' ? entries.find(e => e.id === open.entry && e.content_id === open.content) : undefined)
      setSelected(open.content)
      clearOpen()
    }
    else if (open?.sub === 'new' && can(me, 'content.write')) { setCreating(true); clearOpen() }
    else if (open?.makePosts || open?.waiting) { setMaking(open.makePosts ?? true); clearOpen() }
  }, [open, clearOpen])

  const archived = content.filter((c) => c.archived_at)
  const grouped = entriesByContent(entries)
  const shown = view === 'list' ? content.filter((c) => {
    if (filter === 'archived' || c.archived_at) return filter === 'archived' && !!c.archived_at
    const st = stageOf(c, grouped.get(c.id) ?? [])
    return filter === 'all' || (filter === 'needs' ? st === 'needs' || st === 'edited' : st !== 'needs' && st !== 'edited')
  }) : []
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
            const mine = grouped.get(c.id) ?? []
            const st = stageOf(c, mine)
            const receipt = entryFor(c, mine) ?? previousEntry(c, mine)
            const last = c.revisions[c.revisions.length - 1]
            return (
              <button className="row" key={c.id} onClick={() => openItem(c.id)}>
                <Glyph name={c.kind === 'post' ? 'content' : 'video'} tone={STAGE_TONE[st] === 'warn' ? 'warn' : ''} />
                <span className="row-main">
                  <span className="row-title">{c.title || `Content ${c.id}`}</span>
                  <span className="muted clip">{last.body}</span>
                  <span className="faint">Revision {last.rev} · {dateShort(last.created_at, tz)}</span>
                  {receipt && (deliverySummary(receipt) || receipt.rev !== last.rev) && <span className="faint">Revision {receipt.rev} · {deliverySummary(receipt) || STAGE_LABEL[deliveryStage(receipt)]}</span>}
                </span>
                {c.archived_at ? <Pill>Archived</Pill> : <Pill tone={STAGE_TONE[st]}>{STAGE_LABEL[st]}</Pill>}
              </button>
            )
          })}
        </div>
      ))}

      {making !== false && <MakePostsSheet focus={typeof making === 'number' ? making : undefined} onOpen={openItem} onClose={() => setMaking(false)} />}
      {current && <DetailSheet key={current.id} c={current} revise={revise?.content_id === current.id ? revise : undefined} onClose={() => { setSelected(null); setRevise(undefined) }} onSchedule={() => { const id = current?.id; setSelected(null); go('calendar', { schedule: id ?? true }) }} />}
      {creating && <NewSheet onClose={() => setCreating(false)} onSaved={async (c) => { await refresh(); setCreating(false); setSelected(c.id) }} />}
    </>
  )
}

function DetailSheet({ c, revise, onClose, onSchedule }: { c: Content; revise?: Entry; onClose: () => void; onSchedule: () => void }) {
  const { me, entries, channels, refresh, go } = useStore()
  const tz = me.org.timezone
  const last = c.revisions[c.revisions.length - 1]
  const [review, setReview] = useState(false)
  const [editRev, setEditRev] = useState(last.rev)
  const [withdraw, setWithdraw] = useState(revise)
  const [editing, setEditing] = useState(!!revise)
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
    { label: 'Scheduled', done: !!entryFor(c, entries) && st !== 'held' },
    { label: 'Sent', done: st === 'sent' },
  ]
  const wentOut = entries.some((e) => e.content_id === c.id && (e.deliveries.length > 0 || ['published', 'partial'].includes(e.status)))
  // When it goes out (its scheduled time, else the plan's suggestion) and the platforms it is meant for, for the preview.
  const when = entryFor(c, entries)
  const receipt = when ?? previousEntry(c, entries)
  const scheduled = !service && receipt && ['scheduled','held'].includes(receipt.status) && can(me,'schedule.edit') ? receipt : undefined
  const previewOn = [...new Set([...(c.content_plan?.channels ?? []), ...(when?.destinations ?? c.plan?.channels ?? []).map((id) => channels.find((x) => x.id === id)?.provider)])]
    .filter((p): p is Platform => p === 'facebook' || p === 'instagram' || p === 'youtube')
  if (review) return <ReviewSheet single startId={c.id} onClose={() => setReview(false)} />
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
      {!editing && <TeamWork key={c.id} item={c} />}
      {!service && receipt && <div className="cluster">
        <Pill tone={STAGE_TONE[deliveryStage(receipt)]}>Revision {receipt.rev} · {STAGE_LABEL[deliveryStage(receipt)]}</Pill>
        {deliverySummary(receipt) && <span className="faint">{deliverySummary(receipt)}</span>}
        <button type="button" className="btn sm" onClick={() => go('services', { entry: receipt.id })}>
          {receipt.status === 'held' || receipt.status === 'scheduled' ? 'Preview & manage' : 'View receipt'}
        </button>
      </div>}
      {editing ? (
        <form className="stack" onSubmit={async (ev) => {
          ev.preventDefault()
          const vChanged = JSON.stringify(versions) !== JSON.stringify(savedVersions())
          const data = vChanged ? (() => { const d: Record<string, unknown> = { ...last.data }; if (Object.keys(versions).length) d.versions = versions; else delete d.versions; return d })() : undefined
          if (await run(() => api.edit(c.id, text, { expected_rev: editRev,
            ...(withdraw ? { withdraw: { id: withdraw.id, rev: withdraw.rev, scheduled_at: withdraw.scheduled_at, destinations: withdraw.destinations } } : {}),
            ...(name.trim() !== c.title ? { title: name.trim() } : {}), ...(data ? { data } : {}) }), `Saved as revision ${last.rev + 1}`)) { await refresh(); setWithdraw(undefined); setEditing(false) }
        }}>
          <Field label={service ? 'Title (on YouTube and Facebook)' : 'Title'}><input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={service ? 100 : 300} required aria-label="Title" /></Field>
          <Field label={service ? 'Description' : 'Text'}><textarea className="textarea" value={text} onChange={(e) => setText(e.target.value)} aria-label={service ? 'Description' : 'Text'} rows={6} /></Field>
          {service && <LinkedWords key={last.rev} c={c} title={name} description={text} onTitle={setName} onDesc={setText} />}
          {service && <FromTranscript key={last.rev} c={c} title={name} description={text} onTitle={setName} onDesc={setText} />}
          <AiTools text={text} setText={setText} ctx={{ content_id: c.id }} platforms={(c.content_plan?.channels ?? []) as Platform[]} />
          {c.kind === 'post' && <VersionsEditor text={text} versions={versions} setVersions={setVersions} platforms={(c.content_plan?.channels ?? []) as Platform[]} ctx={{ content_id: c.id }} />}
          {c.kind === 'post' && <PostPreview title={name} text={text} versions={versions} mediaId={last.media_id ?? c.media_id} at={when?.scheduled_at ?? c.plan?.at} platforms={previewOn} />}
          {withdraw ? <Notice tone="warn">Saving cancels the {dateLong(withdraw.scheduled_at, tz)} date at {timeOf(withdraw.scheduled_at, tz)}. The new draft needs approval and a separate schedule confirmation. Other dates stay in place.</Notice> :
          <p className="muted">Saving makes revision {last.rev + 1}. {last.approved ? 'It needs approval again; until then the approved version is what goes out.' : 'Approve it once everything looks right.'}</p>}
          <div className="cluster">
            <button className="btn primary" disabled={busy || !name.trim() || (text === last.body && name.trim() === c.title && JSON.stringify(versions) === JSON.stringify(savedVersions()))}>{withdraw ? 'Unschedule and save draft' : 'Save'}</button>
            <button type="button" className="btn" onClick={() => { setText(last.body); setName(c.title); setVersions(savedVersions()); setWithdraw(undefined); setEditing(false) }}>Cancel</button>
          </div>
        </form>
      ) : (
        <div className="stack">
          {service && <ServiceWhen c={c} airs={airs} onSchedule={onSchedule} />}
          {service ? (
            <div className="stack-s">
              <span className="spread"><span className="eyebrow">Title and description</span>{can(me, 'content.write') && <button className="btn sm" onClick={() => { setText(last.body); setName(c.title); setEditRev(last.rev); setEditing(true) }}><Icon name="edit" size={16} />Edit</button>}</span>
              <span className="row-title">{c.title}</span>
              {last.body.trim() ? <Prose text={last.body} /> : <span className="faint">No description yet. Add one so viewers know what the service is about.</span>}
            </div>
          ) : <Prose text={last.body} />}
          {!service && <VersionsView data={last.data} />}
          {c.kind === 'post' && <PostPreview key={last.rev} title={c.title} text={last.body} versions={(last.data?.versions ?? {}) as Partial<Record<Platform, string>>} mediaId={last.media_id ?? c.media_id} at={when?.scheduled_at ?? c.plan?.at} platforms={previewOn} />}
          {c.content_plan && c.kind === 'post' && planLine(c.content_plan) && <span className="faint">Plan: {planLine(c.content_plan)}</span>}
          <AIDetails c={c} />
          {c.kind === 'post' && <LearnFromEdit c={c} />}
          {aiOf(c.revisions[0])?.part === 'clip' && <ClipPanel key={c.id} c={c} />}
          {service && can(me, 'content.write') && <RecordingPanel key={last.rev} c={c} />}
          {service && <CinematicPanel c={c} />}
          {service && (
            <div className="stack-s">
              <span className="eyebrow">What airs</span>
              <span className="faint">Intro, start and end, closing and blackouts are part of the revision and approved with it.</span>
              <div><button className="btn sm" onClick={() => go('service', { content: c.id, svc: 'airs' })}><Icon name="video" size={16} />Open What airs</button></div>
            </div>
          )}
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
              <button className="btn primary" disabled={busy} onClick={() => setReview(true)}><Icon name="check" size={18} />Review and approve</button>
            )}
            {can(me, 'schedule.edit') && last.approved && !onCalendar && (!when || st === 'sent') && airs?.state !== 'waiting' && <button className="btn primary" onClick={onSchedule}><Icon name="calendar" size={18} />Schedule</button>}
            {can(me, 'content.write') && !service && <button className="btn" onClick={() => { setText(last.body); setName(c.title); setVersions(savedVersions()); setEditRev(last.rev); setWithdraw(scheduled); setEditing(true) }}><Icon name="edit" size={18} />{scheduled ? 'Edit for reapproval' : 'Edit with AI help'}</button>}
            <ShareButton target={service ? { kind: 'service', content_id: c.id } : { kind: 'post', content_id: c.id }} title={c.title || `Content ${c.id}`}
              label={service ? 'Share a service preview' : 'Share'} />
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
  return c.more_history ? <LoadHistory key={`${c.id}-${c.latest_rev}`} id={c.id} /> : <RevisionList c={c} />
}

function LoadHistory({ id }: { id: number }) {
  const history = useLoad(() => api.contentHistory(id))
  if (history.error) return <Notice tone="warn">History could not load. <button className="link-btn" onClick={() => void history.reload()}>Try again</button></Notice>
  return history.data ? <RevisionList c={history.data} /> : <Skeleton rows={2} />
}

function RevisionList({ c }: { c: Content }) {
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
  const { me, go, entries } = useStore()
  const [change, setChange] = useState(false)
  const tz = me.org.timezone
  const last = c.revisions[c.revisions.length - 1]
  const edit = can(me, 'schedule.edit')
  if (!airs) return null
  const entry = 'entry_id' in airs ? entries.find((e) => e.id === airs.entry_id) : undefined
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
          {change && entry && <EntrySheet e={entry} onClose={() => setChange(false)} />}
          {edit && airs.state !== 'publishing' && <span><button className="btn sm" onClick={() => entry ? setChange(true) : go('service', { content: c.id, svc: 'golive' })}>{airs.state === 'held' ? 'Pick a new time' : 'Change date or channels'}</button></span>}
        </div>
      </div>
    )
  }
  if (airs.state === 'aired') {
    const outcome = entry ? deliveryStage(entry) : airs.status === 'published' ? 'sent' : airs.status
    const ok = outcome === 'sent'
    return (
      <div className={`notice ${ok ? 'ok' : 'warn'}`} role="status">
        <Icon name="calendar" size={18} />
        <div className="stack-s">
          <strong>{ok ? 'Aired' : outcome === 'verify' ? 'Check delivery' : outcome === 'partial' ? 'Aired on some channels' : "Didn’t go out"}</strong>
          <span>{at}{series}{airs.rev !== null ? ` · revision ${airs.rev}` : ''}</span>
          {entry && deliverySummary(entry) && <span>{deliverySummary(entry)}</span>}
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
      {plan && <Notice>Suggested time · {dateShort(plan.at!, me.org.timezone)}, {timeOf(plan.at!, me.org.timezone)}{plan.channels.length ? ` on ${plan.channels.map((id) => channels.find((x) => x.id === id)?.name ?? `channel ${id}`).join(' and ')}` : ''}. It is only a suggestion; nothing goes out until an Admin approves it and it is scheduled.</Notice>}
      <span className="eyebrow"><Icon name="spark" size={14} /> {first.data.source ? 'Selected from the transcript' : (first.author_name ?? 'AI drafts') + ' wrote the first draft'}</span>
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
        working ? <JobStatus job={job} what={job.kind === 'transcribe' ? 'transcribed' : job.kind === 'proofread' ? 'checked' : 'made'} verb={job.kind === 'transcribe' ? 'Transcribing first' : job.kind === 'proofread' ? 'Checking the transcript' : 'Making the cinematic version'} onChanged={reload} />
          : <Notice tone="bad">The last try didn't work{job.error ? `: ${plainJobError(job.error).replace(/\.$/, '')}` : ''}.</Notice>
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
  const [pan, setPan] = useState(cut?.pan ?? 0.5)
  const profile = useLoad(async () => can(me, 'jobs.create') ? api.clipProfile(c.id) : null)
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
        <span className="faint">{cut.style === 'study' ? 'Cinematic Bible study' : FORMATS.find((f) => f.key === cut.format)?.label} · {mmss(cut.start)} to {mmss(cut.end)}{cut.captions ? ' · captions' : ''} · part of revision {last.rev}{last.approved ? ', approved' : ', approve it to post this video'}</span>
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
          {fmt === 'vertical' && (profile.data?.style === 'study'
            ? <Notice>Bible study · A cinematic 9:16 clip with the original voice, moving light and an audio waveform.</Notice>
            : profile.data?.video ? <PortraitCrop key={ai.recording_id} id={ai.recording_id} pan={pan} change={setPan} start={s ?? 0} end={e ?? 0} />
            : profile.error ? <Notice tone="warn">{profile.error}</Notice> : null)}
          <label className="check"><input type="checkbox" checked={captions} onChange={() => setCaptions(!captions)} />Captions from the transcript</label>
          {!on && <span className="faint">Turn on Clips in Add-ons to make the video.</span>}
          {on && bad && <span className="faint">{bad}.</span>}
          <div className="cluster">
            <button className="btn primary" disabled={busy || !on || !!bad} onClick={() => void run(async () => {
              await api.makeClip(c.id, { start: s!, end: e!, format: fmt, captions, pan }); await jobs.reload(); setOpen(false)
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

type NewProps = { onClose: () => void; onSaved: (c: Content) => void }
function NewSheet(props: NewProps) {
  const draft = useLoad(readDraft)
  if (draft.data) return <NewEditor {...props} initial={draft.data} />
  return <Sheet title="New post" onClose={props.onClose}>{draft.error ? <Notice tone="warn">{draft.error} <button className="btn sm" onClick={draft.reload}>Retry</button></Notice> : <Skeleton />}</Sheet>
}

function NewEditor({ onClose, onSaved, initial }: NewProps & { initial: Snapshot }) {
  const old = initial.value
  const { channels } = useStore()
  const media = useLoad(() => api.library())
  const settings = useLoad(() => api.thumbnailSettings())
  const [useDefault, setUseDefault] = useState(old.use_default ?? true)
  const [conflict, setConflict] = useState('')
  const [f, setF] = useState({ kind: old.kind ?? 'post', title: old.title ?? '', body: old.body ?? '', media_id: old.media_id ?? '' })
  // The post's plan (goal, dates, platforms). Platforms start as the ones this church has connected.
  const connected = PLATFORMS.filter((p) => channels.some((c) => c.provider === p && c.status !== 'removed'))
  const [plan, setPlan] = useState<PlanBody>(old.plan ?? { goal: 'other', starts_on: null, ends_on: null, channels: connected })
  const [versions, setVersions] = useState<Partial<Record<Platform, string>>>(old.versions ?? {})
  const [suggestTime, suggest] = useState(old.suggest_time ?? false)
  const draft = useAutosave(initial, { ...f, plan, versions, use_default: useDefault, suggest_time: suggestTime })
  const { busy, run } = useDo()
  const post = f.kind === 'post'
  const platforms = (plan.channels ?? []) as Platform[]
  const ctx = { plan, media_id: f.media_id ? Number(f.media_id) : null }
  const tooLong = (Object.entries(versions) as [Platform, string][]).some(([p, v]) => v.length > PLATFORM_LIMIT[p])
  return (
    <Sheet title={post ? 'New post' : 'New content'} eyebrow={old.kind ? 'Resumed draft' : 'Draft'} onClose={() => { if (!busy) void draft.flush().then(onClose, () => {}) }}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        const c = await run(async () => {
          const compose_version = await draft.flush()
          try {
            return await api.createContent({
              compose_version,
              ...f, media_id: f.media_id ? Number(f.media_id) : null,
              ...(post ? { plan, suggest_time: suggestTime, ...(Object.keys(versions).length ? { data: { versions } } : {}) } : {}),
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
        {draft.status(onClose)}
        <Field label="Type"><select className="select" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="post">Post</option><option value="broadcast">Live broadcast (plays a recording)</option></select></Field>
        {post && <PlanFields plan={plan} setPlan={setPlan} />}
        {post && <AiWrite ctx={ctx} platforms={platforms} onUse={(t) => { suggest(true); setF({ ...f, body: t, title: f.title || firstWords(t) }) }} />}
        <Field label="Title"><input className="input" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required aria-label="Title" /></Field>
        <Field label="Text"><textarea className="textarea" rows={post ? 7 : 4} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} required aria-label="Text" /></Field>
        {post && <AiTools text={f.body} setText={(t) => { suggest(true); setF({ ...f, body: t }) }} ctx={ctx} platforms={platforms} />}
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
        {post && <label className="check"><input type="checkbox" checked={suggestTime} onChange={e => suggest(e.target.checked)} />Suggest a posting time for review</label>}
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
