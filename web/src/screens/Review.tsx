import { Evidence } from '../workspace/Evidence'
import { TeamWork } from '../workspace/Team'
import { useRef, useState } from 'react'
import { ApiError, api, can, type Content, type Platform, type ReviewCheck, type ServiceAirs } from '../api'
import { useStore } from '../store'
import { ChannelTag, Icon, Notice, Pill, Sheet, Skeleton, dateLong, timeOf, useDo, useLoad, useToast } from '../ui'
import { clockAt } from './Blackouts'
import { VersionsView } from './PostAI'
import { PostPreview } from './PostPreview'
import { Preview } from './ProgramPreview'
import './Review.css'

type View = Extract<ServiceAirs, { possible: true }>
type DateChoice = { label: string; privacy: string; destinations: number[] }
type Decision = { rev: number; approve: boolean; check?: ReviewCheck }

function labelFor(v: View, tz: string): DateChoice | undefined {
  const p = v.placement
  if (!p || !('at' in p)) return
  const status = p.state === 'held' ? 'On hold' : p.state === 'waiting' ? p.paused ? 'Paused' : 'Waiting' : p.state === 'aired' ? 'Past service' : p.state === 'publishing' ? 'Started' : 'Scheduled'
  return { label: `${status} · ${dateLong(p.at, tz)} · ${timeOf(p.at, tz)}`, privacy: p.privacy ?? '', destinations: p.destinations }
}

function ProgramReview({ v, choice }: { v: View; choice?: DateChoice }) {
  const { me, channels } = useStore()
  const seek = useRef<(t: number) => void>(() => undefined)
  const date = choice ?? labelFor(v, me.org.timezone)
  const prev = v.airing_rev
  const running = v.on_air || v.placement?.state === 'publishing'
  const held = !choice && v.placement?.state === 'held'
  const playing = !choice && v.placement?.state === 'scheduled'
  return (
    <>
      <section className="review-when stack-s">
        <b>{date?.label || 'No date chosen'}</b>
        {date && <div className="cluster">
          {date.destinations.length ? date.destinations.map((id) => {
            const ch = channels.find((x) => x.id === id)
            return <ChannelTag key={id} provider={ch?.provider} name={ch?.name ?? `Channel ${id}`} label />
          }) : <span className="muted">No channels yet</span>}
          {date.privacy && <Pill>YouTube · {date.privacy}</Pill>}
        </div>}
        {running ? <span>A broadcast that has started keeps its running order.</span>
          : held ? <span>Approval leaves this service on hold.</span>
          : playing && prev && prev !== v.rev ? <span>Revision {prev} stays scheduled until you approve revision {v.rev}.</span>
          : !v.approved && prev ? <span>Revision {prev} is still approved. Review the changes in revision {v.rev}.</span>
          : !v.approved ? <span>This service needs approval before it can air.</span> : null}
        {v.changes.length > 0 && <span className="muted">Changed since revision {prev} · {v.changes.join(', ')}</span>}
      </section>
      <div className="stack-s">
        <span className="eyebrow">What airs · {clockAt(Math.round(v.total))}</span>
        <Preview v={v} onSeekReady={(fn) => { seek.current = fn }} />
        <div className="list">
          {v.parts.map((p) => <div key={p.role} className="row">
            <span className="row-main">
              <span className="row-title">{p.role === 'main' ? v.cinematic ? 'Cinematic version' : v.replaced ? 'Replacement recording' : 'Recording' : p.role === 'intro' ? 'Intro' : 'Closing'}</span>
              <span className="faint">{p.role === 'main' ? v.recording : p.title}</span>
            </span>
            <span className="faint num">{p.role === 'main' ? `${clockAt(v.start)} – ${clockAt(v.end)}` : clockAt(p.seconds)}</span>
          </div>)}
          {v.hidden.map((h, i) => <button className="row" key={i} onClick={() => seek.current(h.start_s)}>
            <Icon name="play" size={16} />
            <span className="row-main">
              <span className="row-title">{h.hide ? 'Emergency hide' : h.look === 'picture' ? 'Cover picture' : 'Black screen'} · {h.mute ? 'muted' : 'sound on'}</span>
              <span className="faint num">{clockAt(h.start_s)} – {clockAt(h.end_s)} in the recording</span>
            </span>
          </button>)}
        </div>
      </div>
    </>
  )
}

/** Freeze the opened version even when polling updates the store. The server checks both the revision and the
 * effective program under its write lock. Only an explicit reload replaces the evidence under the decision. */
export function ReviewDecision({ live, choice, onBack, onSkip, onConfirm, onReload, onClose }: {
  live: Content; choice?: DateChoice; onBack?: () => void; onSkip?: () => void; onConfirm: (decision: Decision) => Promise<void>
  onReload: () => void; onClose?: () => void
}) {
  const { me, entries, refresh } = useStore()
  const [c] = useState(live)
  const rev = c.revisions[c.revisions.length - 1]
  const service = c.kind === 'broadcast' && !!c.media_id
  const program = useLoad(async () => service ? api.serviceAirs(c.id) : null)
  const v = program.data?.possible ? program.data : null
  const [error, setError] = useState('')
  const [checked, setChecked] = useState(false)
  const { busy, run } = useDo()
  const current = live.revisions[live.revisions.length - 1]
  const stale = !!live.archived_at || rev.rev !== current.rev || rev.approved !== current.approved || !!v && (v.rev !== rev.rev || v.approved !== rev.approved)
  const mine = entries.filter((e) => e.content_id === c.id && (e.status === 'scheduled' || e.status === 'held'))
  const approver = can(me, 'content.approve')
  const approve = approver && !rev.approved && (!choice || choice.destinations.length > 0) && !(program.data && !program.data.possible && program.data.sound_only)
  const reserve = !!choice && (!approve || !choice.destinations.length)
  const blocked = error || program.error || (stale ? 'This version changed while you were reviewing it.' : '')
  const check = v?.review_key ? { review_key: v.review_key, timings_checked: checked } : undefined
  const confirm = () => run(async () => {
    try {
      await onConfirm({ rev: rev.rev, approve, check })
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) { setError(e.message); return }
      throw e
    }
  })
  const act = choice ? approve ? 'Approve and schedule' : rev.approved && choice.destinations.length ? 'Schedule it' : 'Keep this date' : onSkip ? 'Approve and next' : 'Approve'
  const content = (
    <div className="stack review-decision">
      <div className="cluster"><Pill tone={rev.approved ? 'ok' : 'warn'}>{rev.approved ? 'Approved' : rev.rev > 1 ? 'Edited, needs approval' : 'Needs approval'}</Pill><span className="faint">Revision {rev.rev}</span></div>
      {choice && <b className="review-name">{rev.title || c.title}</b>}
      {!service && mine.map((e) => <span key={e.id} className="muted">{e.status === 'held' ? 'On hold' : 'Scheduled'} · {dateLong(e.scheduled_at, me.org.timezone)} · {timeOf(e.scheduled_at, me.org.timezone)}</span>)}
      {service && !program.data && !program.error && <Skeleton rows={3} />}
      {v && rev.rev === v.rev && <ProgramReview v={v} choice={choice} />}
      {program.data && !program.data.possible && <Notice tone="warn">{program.data.sound_only ? 'This is audio only. Keep the date and prepare a cinematic version before approval.' : 'No playable recording is available. Check the file in What airs.'}</Notice>}
      {c.kind === 'post' && !mine.length && c.plan?.at && <Notice>Suggested time · {dateLong(c.plan.at, me.org.timezone)} at {timeOf(c.plan.at, me.org.timezone)} ({me.org.timezone}). Approving the post leaves the time and channels for a scheduler to confirm.</Notice>}
      {c.kind === 'post' ? <PostPreview title={rev.title || c.title} text={rev.body} versions={(rev.data?.versions ?? {}) as Partial<Record<Platform, string>>} mediaId={rev.media_id ?? c.media_id} at={mine[0]?.scheduled_at ?? c.plan?.at} /> : (
        <div className="stack-s">
          <span className="eyebrow">Description</span><p className="review-body">{rev.body || 'No description yet'}</p>
          {rev.thumbnail_id ? <img className="review-cover" src={`/api/library/${rev.thumbnail_id}/file`} alt="Upcoming thumbnail" /> : <span className="faint">No thumbnail selected. YouTube can use a frame from the video.</span>}
        </div>
      )}
      {!!c.revisions[0]?.data.source && <Evidence key={`proof-${c.id}`} item={c} />}
      <TeamWork key={`team-${c.id}`} item={c} review />
      <VersionsView data={rev.data} />
      {approve && v?.timing_review && <Notice tone="warn"><span className="stack-s">
        <b>These timings came from a different recording.</b>
        <label className="check"><input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)} />I checked the start, end and hidden sections on this recording.</label>
      </span></Notice>}
      {blocked ? <Notice tone="warn"><span className="stack-s"><span>{blocked}</span>
        <span><button className="btn sm" disabled={busy} onClick={() => void run(async () => { await refresh(); onReload() })}>Review latest version</button></span>
      </span></Notice>
        : approve ? <span className="muted">You’re approving revision {rev.rev}{service ? ', including the words, thumbnail and running order' : ''}. Later edits need a new approval.</span>
        : reserve && (!rev.approved || !choice.destinations.length) ? <span className="muted">This keeps the date. {choice.destinations.length ? 'An Admin still needs to approve the service.' : 'Add channels to the schedule before it can air.'}</span>
        : !approver && <span className="muted">An Admin approves this.</span>}
      <div className="cluster">
        {onBack && <button className="btn" disabled={busy} onClick={onBack}>Back</button>}
        {(approve || reserve) && <button className="btn primary" disabled={busy || !!blocked || (service && approve && (!check || !v?.total || (v.timing_review && !checked)))} onClick={() => void confirm()}><Icon name="check" size={18} />{act}</button>}
        {onSkip && <button className="btn" disabled={busy} onClick={onSkip}>Skip for now</button>}
      </div>
    </div>
  )
  return onClose ? <Sheet title={rev.title || c.title || `Content ${c.id}`} eyebrow="Review" onClose={onClose}>{content}</Sheet> : content
}

export function ReviewSheet({ startId, onClose, single = false }: { startId: number; onClose: () => void; single?: boolean }) {
  const { content, refresh } = useStore()
  const toast = useToast()
  const [id, setId] = useState(startId)
  const [version, setVersion] = useState(0)
  const c = content.find((x) => x.id === id && !x.archived_at)
  const next = !single && content.find((x) => x.id !== id && !x.archived_at && !x.revisions[x.revisions.length - 1].approved)
  if (!c) return <Sheet title="Review" onClose={onClose}><Notice>This item is no longer available.</Notice><button className="btn primary" onClick={onClose}>Done</button></Sheet>
  return <ReviewDecision key={`${id}:${version}`} live={c} onClose={onClose} onSkip={next ? () => setId(next.id) : undefined}
    onReload={() => setVersion((v) => v + 1)}
    onConfirm={async ({ rev, check }) => {
      await api.approve(id, rev, check)
      await refresh()
      toast(`Revision ${rev} approved`)
      if (next) setId(next.id)
      else onClose()
    }} />
}
