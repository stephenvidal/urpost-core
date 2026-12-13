import { TeamWork } from '../workspace/Team'
import { useEffect, useState } from 'react'
import { aiOf, api, can, plainJobError, type Content, type Platform } from '../api'
import { deliverySummary, STAGE_LABEL, STAGE_TONE, stageOf, useStore, type SvcPage } from '../store'
import { Card, ChannelTag, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Prose, Skeleton, Tabs, dateLong, timeOf, useDo, useLoad } from '../ui'
import { AIDetails, ApproveHint, ArchiveZone, History, ServiceWhen } from './Content'
import { CoverPanel } from './CoverPanel'
import { WhatAirsEditor } from './WhatAirs'
import { LinkedWords } from './PreparedWords'
import { FromTranscript } from './FromTranscript'
import { AiTools } from './PostAI'
import { ShareButton } from './Share'
import { SeriesTag } from './Services'
import { PreflightTab, ReceiptTab, ReachStats, serviceEntry, useBroadcast } from './ServiceTabs'
import { Readiness, useReadiness } from './Readiness'
import { ReviewSheet } from './Review'
import { PlanBSheet } from './PlanB'
import { MakePostsSheet } from './Board'
import { EntrySheet } from './Calendar'
import { useLiveRoom } from './LiveStatus'

const TABS: { id: SvcPage; label: string }[] = [
  { id: 'overview', label: 'Overview' }, { id: 'airs', label: 'What airs' }, { id: 'words', label: 'Words and thumbnail' },
  { id: 'golive', label: 'Go live' }, { id: 'after', label: 'After' },
]

/** Is this content a live service (a broadcast with a recording)? Those get their own page; posts keep their sheet. */
export const isService = (c: Content | undefined) => !!c && c.kind === 'broadcast' && !!c.media_id

/** One page for one service, in the order the week happens: Overview (is it ready, when it airs, approval), What airs
 *  (the recording, intro and closing, blackouts, the cinematic version), Words and thumbnail, Go live (channels,
 *  pre-flight, control room, Plan B, the receipt) and After (transcript, posts made from it, reach). One rule (Phase 2):
 *  approving covers everything viewers see in the exact revision shown, what airs included; the emergency hide on
 *  What airs is the only change that skips approval, and it can only hide. */
export function ServicePage() {
  const { me, content, entries, open, go } = useStore()
  const id = open?.content ?? (() => { try { return Number(localStorage.getItem('service-id')) || null } catch { return null } })()
  const [tab, setTab] = useState<SvcPage>(open?.svc ?? 'overview')
  useEffect(() => { if (open?.svc) setTab(open.svc) }, [open])
  useEffect(() => { if (id) try { localStorage.setItem('service-id', String(id)) } catch { /* optional */ } }, [id])
  const c = content.find((x) => x.id === id)
  const entry = c ? serviceEntry(entries, c.id) : null
  const { b, loaded, reload } = useBroadcast(entry?.id ?? null)
  const [reviewing, setReviewing] = useState(false)
  const ready = useReadiness(entry && ['scheduled', 'held'].includes(entry.status) ? entry : null, c, () => setReviewing(true))
  if (!c) return content.length ? (
    <>
      <PageHead title="Service" />
      <Empty icon="calendar" title="That service isn't here" action={<button className="btn primary" onClick={() => go('services')}>See every service</button>}>It may have been archived or deleted.</Empty>
    </>
  ) : <Skeleton rows={4} />
  const last = c.revisions[c.revisions.length - 1]
  const tz = me.org.timezone
  const when = c.airs && 'at' in c.airs ? `${dateLong(c.airs.at, tz)} · ${timeOf(c.airs.at, tz)}` : 'No date yet'
  const series = c.airs && 'series' in c.airs && c.airs.series ? `${c.airs.series} · ` : ''
  const check = b ? Object.values(b.checks).sort((x, y) => +new Date(y.at) - +new Date(x.at))[0] : undefined
  const dots: Partial<Record<SvcPage, 'ok' | 'warn' | 'bad'>> = {
    overview: ready.missing.length ? 'warn' : undefined,
    golive: b?.status === 'live' ? 'bad' : check ? (check.ok ? 'ok' : 'bad') : undefined,
  }
  const change = (t: SvcPage) => { setTab(t); document.getElementById('main')?.scrollTo({ top: 0 }) }
  return (
    <>
      <button className="back" onClick={() => go('services')}><Icon name="chevron" size={16} />Services</button>
      <PageHead eyebrow={`${series}${when}`} title={c.title || `Service ${c.id}`} help={`service.${tab}`}>
        {can(me, 'content.approve') && !last.approved && !c.archived_at && <button className="btn primary" onClick={() => setReviewing(true)}><Icon name="check" size={18} />Review and approve</button>}
        <ShareButton target={{ kind: 'service', content_id: c.id }} title={c.title || `Service ${c.id}`} label="Share" />
      </PageHead>
      <Tabs label="Service" tabs={TABS.map((t) => ({ ...t, dot: dots[t.id] ?? null }))} value={tab} onChange={change} />
      {c.archived_at && <Notice>Archived. It is kept exactly as it was and can't be changed until it's restored from Settings › Recently removed or Posts › Archived.</Notice>}
      {tab === 'overview' && <Overview c={c} readyBlock={entry && ['scheduled', 'held'].includes(entry.status) ? <Readiness entry={entry} content={c} onReview={() => setReviewing(true)} /> : null} onTab={change} onReview={() => setReviewing(true)} />}
      {tab === 'airs' && <WhatAirsEditor c={c} onReview={() => setReviewing(true)} />}
      {tab === 'words' && <Words c={c} />}
      {tab === 'golive' && <GoLive c={c} entryId={entry?.id ?? null} b={b} loaded={loaded} reload={reload} />}
      {tab === 'after' && <After c={c} entryId={entry?.id ?? null} broadcastId={b && ['completed'].includes(b.status) ? b.id : null} />}
      {reviewing && <ReviewSheet startId={c.id} onClose={() => setReviewing(false)} />}
    </>
  )
}

function Overview({ c, readyBlock, onTab, onReview }: { c: Content; readyBlock: React.ReactNode; onTab: (t: SvcPage) => void; onReview: () => void }) {
  const { me, go } = useStore()
  const last = c.revisions[c.revisions.length - 1]
  const airs = c.airs ?? null
  const onCalendar = !!airs && ['scheduled', 'held', 'publishing'].includes(airs.state)
  return (
    <>
      {readyBlock ?? (
        <section className="stack">
          <div className="list">
            <OverviewLine ok={!!(last.media_id ?? c.media_id)} title="Recording" detail="The video that airs" onClick={() => onTab('airs')} />
            <OverviewLine ok={!!c.title.trim() && !!last.body.trim()} title="Title and description" detail={last.body.trim() ? `${last.body.trim().length} characters` : 'No description yet'} onClick={() => onTab('words')} />
            <OverviewLine ok={!!last.thumbnail_id} title="Thumbnail" detail={last.thumbnail_id ? 'Chosen' : 'None yet'} onClick={() => onTab('words')} />
            <OverviewLine ok={last.approved} title="Approved" detail={last.approved ? `Revision ${last.rev}` : `Revision ${last.rev} waits for an Admin`} onClick={can(me, 'content.approve') && !last.approved ? onReview : undefined} />
          </div>
        </section>
      )}
      <CinematicStatus c={c} onTab={onTab} onReview={can(me, 'content.approve') ? onReview : undefined} />
      <Card title="When it airs">
        <ServiceWhen c={c} airs={airs} onSchedule={() => go('calendar', { schedule: c.id })} />
        {!onCalendar && !c.archived_at && <SeriesTag contentId={c.id} seriesId={c.series_id} />}
      </Card>
      {!c.archived_at && <TeamWork key={c.id} item={c} />}
      <Card title="Approval">
        <div className="cluster">{last.approved ? <Pill tone="ok">Revision {last.rev} approved</Pill> : <Pill tone="warn">Revision {last.rev} needs approval</Pill>}</div>
        {!last.approved && can(me, 'content.approve') && <ApproveHint c={c} airs={airs} />}
        {!last.approved && !can(me, 'content.approve') && <p className="muted">An Admin approves. Approving covers the title, description, video and thumbnail of this exact revision.</p>}
        {can(me, 'content.approve') && !last.approved && !c.archived_at && <div><button className="btn primary" onClick={onReview}><Icon name="check" size={18} />Review and approve</button></div>}
      </Card>
      <AIDetails c={c} />
      <History c={c} />
      {!c.archived_at && <ArchiveZone c={c} onDone={() => go('services')} />}
    </>
  )
}

/** Where this service's cinematic version is, on the Overview, so nobody has to find it on What airs (Dec 10, 2026:
 *  a transcript check sat waiting there and the Schedule sheet only offered the original). Shown only once a cinematic
 *  version is being made, waits for someone, exists, or is needed (a sound recording). */
function CinematicStatus({ c, onTab, onReview }: { c: Content; onTab: (t: SvcPage) => void; onReview?: () => void }) {
  const last = c.revisions[c.revisions.length - 1]
  const st = useLoad(() => api.cinematic(c.id).catch(() => null))
  const reload = st.reload
  useEffect(() => { void reload() }, [last.rev, last.approved]) // eslint-disable-line react-hooks/exhaustive-deps
  const v = st.data
  if (!v || !v.possible || c.archived_at) return null
  const job = v.transcribe_job ?? v.proofread_job ?? v.job ?? null
  const working = !!job && (job.status === 'queued' || job.status === 'leased')
  const review = v.review ?? null
  const left = review?.status === 'open' ? review.items.filter((i) => !i.decision).length : 0
  const newest = v.versions?.[v.versions.length - 1]
  if (!working && !job && !review && !newest && !v.using && !v.sound_only) return null
  const open = () => {  // What airs, scrolled to its Cinematic version panel
    onTab('airs')
    window.setTimeout(() => document.querySelector('[data-testid="cinematic-panel"]')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 400)
  }
  const follows = 'You can schedule the service now: once the cinematic revision is approved, its date moves to that video by itself.'
  let tone: 'ok' | 'warn' | 'bad' = 'warn', title: string, detail: string, action = 'Open What airs'
  if (v.using) {
    tone = last.approved ? 'ok' : 'warn'
    title = last.approved ? 'The cinematic version airs' : `Approve revision ${last.rev} to air the cinematic version`
    detail = last.approved ? `Revision ${last.rev}, approved. Any date on the calendar airs it.` : 'It is ready. Until it is approved the earlier approved revision airs.'
  } else if (review?.status === 'open' && !working) {
    title = 'The cinematic version waits for you'
    detail = `Check ${left || review.items.length} ${(left || review.items.length) === 1 ? 'place' : 'places'} in the transcript first; the video is made once you finish. ${follows}`
    action = 'Check the transcript'
  } else if (working) {
    title = job!.kind === 'transcribe' ? 'Transcribing for the cinematic version' : job!.kind === 'proofread' ? 'Checking the transcript' : 'Making the cinematic version'
    detail = `${job!.stage || (job!.status === 'queued' ? `${job!.waiting || 'Waiting its turn'}.` : 'Under way.')} It comes back as a new revision to approve. ${follows}`
  } else if (job?.status === 'failed') {
    tone = 'bad'; title = "The cinematic version didn't work"; detail = plainJobError(job.error) || 'Try again on What airs.'; action = 'Try again on What airs'
  } else if (newest) {
    title = 'A cinematic version is ready'
    detail = 'This service airs its original recording. Choose Air the cinematic version on What airs, then approve the new revision.'
  } else {
    title = 'This recording needs its cinematic version'; detail = 'It has sound only, so it airs as its cinematic version once that is made and approved.'
    action = 'Make it on What airs'
  }
  return (
    <Card title="Cinematic version" flush>
      <div className="row" data-testid="overview-cinematic">
        <Glyph name={tone === 'ok' ? 'check' : 'alert'} tone={tone} />
        <span className="row-main"><span className="row-title">{title}</span><span className="faint">{detail}</span></span>
      </div>
      <div className="card-foot cluster">
        {v.using && !last.approved && onReview ? <button className="btn primary" onClick={onReview}><Icon name="check" size={18} />Review and approve</button>
          : <button className="btn" onClick={open}>{action}</button>}
      </div>
    </Card>
  )
}

function OverviewLine({ ok, title, detail, onClick }: { ok: boolean; title: string; detail: string; onClick?: () => void }) {
  const body = <>
    <Glyph name={ok ? 'check' : 'alert'} tone={ok ? 'ok' : 'warn'} />
    <span className="row-main"><span className="row-title">{title}</span><span className="faint">{detail}</span></span>
    {onClick && <span className="chev"><Icon name="chevron" size={20} /></span>}
  </>
  return onClick ? <button className="row" onClick={onClick}>{body}</button> : <div className="row">{body}</div>
}

function Words({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const last = c.revisions[c.revisions.length - 1]
  const [editRev, setEditRev] = useState(last.rev)
  const [editing, setEditing] = useState(false)
  const [text, setText] = useState(last.body)
  const [name, setName] = useState(c.title)
  const { busy, run } = useDo()
  const mayEdit = can(me, 'content.write') && !c.archived_at
  return (
    <>
      <Card title="Title and description">
        {editing ? (
          <form className="stack" onSubmit={async (ev) => {
            ev.preventDefault()
            if (await run(() => api.edit(c.id, text, { expected_rev: editRev, ...(name.trim() !== c.title ? { title: name.trim() } : {}) }), `Saved as revision ${last.rev + 1}`)) { await refresh(); setEditing(false) }
          }}>
            <Field label="Title (on YouTube and Facebook)"><input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} required aria-label="Title" /></Field>
            <Field label="Description"><textarea className="textarea" value={text} onChange={(e) => setText(e.target.value)} aria-label="Description" rows={6} /></Field>
            <LinkedWords key={last.rev} c={c} title={name} description={text} onTitle={setName} onDesc={setText} />
            <FromTranscript key={last.rev} c={c} title={name} description={text} onTitle={setName} onDesc={setText} />
            <AiTools text={text} setText={setText} ctx={{ content_id: c.id }} platforms={(c.content_plan?.channels ?? []) as Platform[]} />
            <p className="muted">Saving makes revision {last.rev + 1}. {last.approved ? 'It needs approval again; until then the approved version is what airs.' : 'An Admin approves once everything looks right.'}</p>
            <div className="cluster">
              <button className="btn primary" disabled={busy || !name.trim() || (text === last.body && name.trim() === c.title)}>Save</button>
              <button type="button" className="btn" onClick={() => { setText(last.body); setName(c.title); setEditing(false) }}>Cancel</button>
            </div>
          </form>
        ) : (
          <>
            <span className="row-title">{c.title}</span>
            {last.body.trim() ? <Prose text={last.body} /> : <span className="faint">No description yet. Add one so viewers know what the service is about.</span>}
            {mayEdit && <div><button className="btn" onClick={() => { setText(last.body); setName(c.title); setEditRev(last.rev); setEditing(true) }}><Icon name="edit" size={18} />Edit the words</button></div>}
          </>
        )}
      </Card>
      <Card><CoverPanel c={c} /></Card>
    </>
  )
}

function GoLive({ c, entryId, b, loaded, reload }: { c: Content; entryId: number | null; b: ReturnType<typeof useBroadcast>['b']; loaded: boolean; reload: () => Promise<unknown> }) {
  const { me, entries, channels, go } = useStore()
  const { room } = useLiveRoom()
  const [planB, setPlanB] = useState(false)
  const [changing, setChanging] = useState(false)
  const e = entries.find((x) => x.id === entryId)
  const tz = me.org.timezone
  if (!e) return (
    <Empty icon="calendar" title="Not on the calendar yet" action={can(me, 'schedule.edit') && c.revisions[c.revisions.length - 1].approved ? <button className="btn primary" onClick={() => go('calendar', { schedule: c.id })}><Icon name="calendar" size={18} />Schedule it</button> : undefined}>
      Once it has a date and channels, the checks before it airs, the control room and the receipt show here.
    </Empty>
  )
  const mine = room && room.content_id === c.id
  const ended = !!b && ['completed', 'recovery_required', 'canceled'].includes(b.status)
  const upcoming = ['scheduled', 'held'].includes(e.status)
  return (
    <>
      {mine && (
        <button className={`onair ${room.ended ? 'done' : ''}`} onClick={() => go('live')}>
          <Pill tone={room.ended ? 'ok' : 'live'}>{room.ended ? 'Ended' : 'On air'}</Pill>
          <b className="clip">Control room</b>
          <span className="go">Open<Icon name="chevron" size={16} /></span>
        </button>
      )}
      {deliverySummary(e) && <b>Revision {e.rev} · {deliverySummary(e)}</b>}
      <Card title={ended ? 'Channel receipts' : 'Where it goes'} flush>
        <div className="list">
          {e.destinations.length === 0 && <div className="row"><span className="row-main"><span className="faint">No channel yet.</span></span></div>}
          {e.destinations.map((id) => {
            const ch = channels.find((x) => x.id === id)
            const delivery = e.deliveries.find((d) => d.channel_id === id)
            const ok = ended ? delivery?.status === 'sent' : ch?.status === 'connected'
            return (
              <div className="row" key={id}>
                <Glyph name="channels" tone={ok ? 'ok' : 'warn'} />
                <span className="row-main"><span className="row-title"><ChannelTag provider={ch?.provider} name={ch?.name ?? `Channel ${id}`} label /></span><span className="faint">{ended ? (delivery ? delivery.status === 'unknown' ? 'Check the channel' : delivery.status[0].toUpperCase() + delivery.status.slice(1) : 'No receipt') : ok ? 'Login checked' : ch?.status === 'error' ? 'Login stopped working' : 'Login not checked yet'}</span></span>
              </div>
            )
          })}
        </div>
        <div className="card-foot cluster">
          <span className="faint">{dateLong(e.scheduled_at, tz)} · {timeOf(e.scheduled_at, tz)}</span>
          {can(me, 'schedule.edit') && <button className="btn sm" onClick={() => setChanging(true)}>{upcoming ? 'Change date or channels' : 'See the entry'}</button>}
        </div>
      </Card>
      {upcoming && (
        <div className="cluster">
          {can(me, 'schedule.edit') && <button className="btn" onClick={() => setPlanB(true)}><Icon name="alert" size={18} />Plan B: go live by hand</button>}
        </div>
      )}
      <Card title="Checks before it airs">
        {b ? <PreflightTab entryId={e.id} b={b} reload={reload} />
          : loaded ? <p className="muted">No checks have run yet. urPost checks the recording, logins and channels the day before, an hour before and 15 minutes before it airs.</p>
          : <Skeleton rows={2} />}
      </Card>
      {(ended || b?.status === 'live') && <Card title={b?.status === 'live' ? 'On air' : 'Receipt'}><ReceiptTab entryId={e.id} b={b} reload={reload} /></Card>}
      {planB && <PlanBSheet entryId={e.id} onClose={() => setPlanB(false)} />}
      {changing && <EntrySheet e={e} onClose={() => setChanging(false)} />}
    </>
  )
}

function After({ c, entryId, broadcastId }: { c: Content; entryId: number | null; broadcastId: number | null }) {
  const { me, content, entries, go } = useStore()
  const cin = useLoad(() => api.cinematic(c.id).catch(() => null))
  const [making, setMaking] = useState(false)
  const rec = c.media_id
  const posts = content.filter((x) => x.kind === 'post' && !x.archived_at && aiOf(x.revisions[0])?.recording_id === rec)
  const t = cin.data?.transcript
  const review = cin.data?.review
  return (
    <>
      {can(me, 'content.write') && <div className="cluster"><button className="btn primary" onClick={() => go('week', { content: c.id, rev: entries.find(e => e.id === entryId && e.status === 'published')?.rev ?? c.latest_rev })}><Icon name="spark" size={18} />Open weekly studio</button></div>}
      <Card title="Transcript">
        {!cin.data ? <Skeleton rows={1} /> : t ? (
          <p className="muted">{review?.status === 'open' ? 'A transcript is ready, and some places need a look before it is used.' : review ? 'Transcript checked.' : 'A transcript is ready.'} {t.words ? '' : 'It has no word times, so a cinematic version needs a fresh one.'}</p>
        ) : <p className="muted">No transcript yet. Make one from the recording in Studio › Files, or with Make posts.</p>}
        <div><button className="btn" onClick={() => go('library', { studio: 'files' })}>Open Studio files</button></div>
      </Card>
      <Card title="Posts from this service" flush>
        {posts.length === 0 ? <div className="row"><span className="row-main"><span className="faint">None yet. Make posts writes clips, quotes, a reminder and study notes as drafts; an Admin approves each one.</span></span></div> : (
          <div className="list">
            {posts.map((p) => {
              const st = stageOf(p, entries)
              return (
                <button key={p.id} className="row" onClick={() => go('content', { content: p.id })}>
                  <Glyph name="content" />
                  <span className="row-main"><span className="row-title">{p.title || `Post ${p.id}`}</span><span className="muted clip">{p.revisions[p.revisions.length - 1].body}</span></span>
                  <Pill tone={STAGE_TONE[st]}>{STAGE_LABEL[st]}</Pill>
                </button>
              )
            })}
          </div>
        )}
        {can(me, 'jobs.create') && (
          <div className="card-foot cluster">
            {broadcastId ? <button className="btn primary" onClick={() => setMaking(true)}><Icon name="spark" size={18} />Make posts</button>
              : <span className="faint">Make posts opens once this service has aired.</span>}
          </div>
        )}
      </Card>
      {entryId && <Card title="Reach"><ReachStats entryId={entryId} /></Card>}
      {making && broadcastId && <MakePostsSheet focus={broadcastId} onOpen={(id) => go('content', { content: id })} onClose={() => setMaking(false)} />}
    </>
  )
}
