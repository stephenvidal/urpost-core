import { useEffect, useState } from 'react'
import { PostPreview } from './PostPreview'
import { api, can, type Platform, type Entry, type Series, type Slot, type Website } from '../api'
import { deliveryStage, deliverySummary, STAGE_LABEL, STAGE_TONE, useStore } from '../store'
import { SlotDetails } from './SlotDetails'
import { OpenSlot, SchedulesPanel } from './Services'
import { ScheduleWizard } from './ScheduleWizard'
import { StreamboxCard } from './Streambox'
import { dateLong, dayKey, ChannelTag, Empty, Field, Glyph, Icon, isoToZoned, Notice, PageHead, Pill, Sheet, Skeleton, Tabs, timeOf, useDo, useLoad, useToast, zonedToIso, type Tone } from '../ui'

type View = 'upcoming' | 'past' | 'month' | 'schedules'
const VIEWS: { id: View; label: string }[] = [{ id: 'upcoming', label: 'Upcoming' }, { id: 'past', label: 'Past' }, { id: 'month', label: 'Calendar' }, { id: 'schedules', label: 'Schedules' }]
function entryTone(e: Entry): Tone {
  return e.status === 'cancelled' ? '' : e.live && e.status === 'publishing' ? 'live' : STAGE_TONE[deliveryStage(e)]
}
function entryLabel(e: Entry) {
  if (e.status === 'published' && e.deliveries.length > 0 && e.deliveries.every(d => d.website === 'draft')) return 'Draft delivered'
  return e.status === 'cancelled' ? 'Cancelled' : e.live && e.status === 'publishing' ? 'On air' : STAGE_LABEL[deliveryStage(e)]
}

type Upcoming = Entry | { s: Series; slot: Slot; scheduled_at: string }

export function ServicesScreen({ calendar = false }: { calendar?: boolean }) {
  const { me, content, entries, channels, ready, open, clearOpen, go } = useStore()
  const [view, setView] = useState<View>(calendar ? 'month' : 'upcoming')
  const dates = useLoad(() => api.series())
  const [entryId, setEntryId] = useState<number | null>(null)
  const [scheduling, setScheduling] = useState<boolean | number | 'classic'>(false)
  const tz = me.org.timezone
  const byId = new Map(content.map((c) => [c.id, c]))
  const title = (e: Entry) => {
    const c = byId.get(e.content_id)
    return c?.revisions.find((r) => r.rev === e.rev)?.title || c?.title || `Content ${e.content_id}`
  }
  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const tag = (id: number) => <ChannelTag key={id} provider={channels.find((c) => c.id === id)?.provider} name={channelName(id)} size={18} />

  useEffect(() => {
    if (open?.view) { setView(open.view); clearOpen() }
    else if (open?.entry) { setEntryId(open.entry); clearOpen() }
    else if (open?.schedule) { setScheduling(open.schedule); clearOpen() }
  }, [open, clearOpen])

  // Finished either way: a partly sent or failed entry is in the past and waits on Today, not in Upcoming.
  const done = (e: Entry) => ['published', 'partial', 'failed', 'cancelled'].includes(e.status)
  const shown: Upcoming[] = entries.filter((e) => view === 'upcoming' ? !done(e) : view === 'past' && done(e))
  if (view === 'upcoming') for (const s of dates.data ?? []) {
    if (s.active) for (const slot of s.slots) {
      if (slot.status === 'open') shown.push({ s, slot, scheduled_at: slot.scheduled_at })
    }
  }
  shown.sort((a, b) => (+new Date(a.scheduled_at) - +new Date(b.scheduled_at)) * (view === 'past' ? -1 : 1))
  const days = shown.reduce<{ key: string; at: string; items: Upcoming[] }[]>((acc, e) => {
    const k = dayKey(e.scheduled_at, tz)
    const g = acc[acc.length - 1]?.key === k ? acc[acc.length - 1] : undefined
    if (g) g.items.push(e); else acc.push({ key: k, at: e.scheduled_at, items: [e] })
    return acc
  }, [])
  const todayKey = dayKey(new Date().toISOString(), tz)
  const current = entries.find((e) => e.id === entryId)

  return (
    <>
      <PageHead eyebrow={me.org.name} title={calendar ? 'Calendar' : 'Services'} help={`services.${view}`}>
        {can(me, 'schedule.edit') && <button className="btn primary" onClick={() => setScheduling(true)}><Icon name="plus" size={18} />Schedule a service</button>}
      </PageHead>
      <Tabs label="Services" tabs={VIEWS} value={view} onChange={setView} />
      {view === 'upcoming' && <StreamboxCard />}
      {dates.error && view !== 'past' && <Notice tone="warn">{dates.error} <button className="btn sm" onClick={() => void dates.reload()}>Reload</button></Notice>}
      {view === 'schedules' && <SchedulesPanel list={dates} />}
      {view === 'month' && <MonthView dates={dates} title={title} onOpen={(id) => { const x = entries.find((v) => v.id === id); if (x?.live) go('service', { content: x.content_id }); else setEntryId(id) }} />}

      {view !== 'schedules' && view !== 'month' && (!ready ? <Skeleton rows={3} /> : days.length === 0 ? (
        view === 'upcoming' ? !dates.data ? null : (
          <Empty icon="calendar" title="No services coming up" action={can(me, 'schedule.edit') ? (
            <div className="cluster"><button className="btn primary" onClick={() => setView('schedules')}><Icon name="plus" size={18} />Add a weekly schedule</button>
              <button className="btn" onClick={() => setScheduling(true)}>Schedule one service</button></div>) : undefined}>
            A weekly schedule makes each week's date for you, and an approved recording fills it. For a one-off, schedule a single service.
          </Empty>
        ) : <Empty icon="history" title="Nothing has aired yet">Services that went out, with their receipts, show here.</Empty>
      ) : days.map((d) => {
        const [, m, dd] = d.key.split('-')
        const mon = new Date(Date.UTC(2000, Number(m) - 1, 1)).toLocaleString('en-US', { month: 'short', timeZone: 'UTC' })
        return (
          <section key={d.key} className={`day ${d.key === todayKey ? 'today' : ''}`} aria-label={dateLong(d.at, tz)}>
            <div className="date"><b>{Number(dd)}</b><span>{mon}</span><strong>{dateLong(d.at, tz)}</strong></div>
            <div className="list">
              {d.items.map((e) => 'slot' in e
                ? <OpenSlot key={`slot-${e.slot.id}`} x={e.slot} s={e.s} reload={dates.reload} />
                : <button className="row calendar-entry" key={e.id} onClick={() => (e.live ? go('service', { content: e.content_id }) : setEntryId(e.id))}>
                  <span className="time">{timeOf(e.scheduled_at, tz)}</span>
                  <span className="row-main">
                    <span className={e.live ? 'slot-title' : 'row-title'}>{title(e)}</span>
                    {e.live && e.rev && <span className="faint">Revision {e.rev}{(byId.get(e.content_id)?.latest_rev ?? 0) > e.rev && e.status === 'scheduled'  ? ' airs unless a newer version is approved' : ''}</span>}
                    {e.status !== 'cancelled' && deliverySummary(e) && <span className="faint">{deliverySummary(e)}</span>}
                    <span className="faint ctags">{e.destinations.length ? e.destinations.map(tag) : 'No channel'}</span>
                  </span>
                  <span className="stack-s" style={{ alignItems: 'flex-end' }}>{e.live && e.status !== 'publishing' && <Pill>Service</Pill>}<Pill tone={entryTone(e)}>{entryLabel(e)}</Pill></span>
                </button>
              )}
            </div>
          </section>
        )
      }))}

      {current && <EntrySheet e={current} onClose={() => setEntryId(null)} />}
      {scheduling === true && <ScheduleWizard onClose={() => { setScheduling(false); void dates.reload() }} onClassic={() => setScheduling('classic')} />}
      {(typeof scheduling === 'number' || scheduling === 'classic') && <ScheduleSheet start={typeof scheduling === 'number' ? scheduling : undefined} onClose={() => setScheduling(false)} onOpenEntry={(id) => { setScheduling(false); setEntryId(id) }} />}
    </>
  )
}

export function EntrySheet({ e, onClose }: { e: Entry; onClose: () => void }) {
  const { me, content, channels, refresh, go } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const [changing, setChanging] = useState(false)
  const [confirmChannel, setConfirmChannel] = useState<number | null>(null)
  const c = content.find((x) => x.id === e.content_id)
  const sent = c?.revisions.find(r => r.rev === e.rev)
  const t = sent?.title || (sent ? 'Post' : c?.title) || `Content ${e.content_id}`
  const platforms = [...new Set(e.destinations.map(id => channels.find(ch => ch.id === id)?.provider))]
    .filter((p): p is Platform => p === 'facebook' || p === 'instagram' || p === 'youtube')
  const receiptIds = [...new Set([...e.destinations, ...e.deliveries.map((d) => d.channel_id)])]
  const failed = e.deliveries.filter((d) => d.status === 'failed').length
  const finished = e.status === 'partial' || e.status === 'failed'

  const channelName = (id: number) => channels.find((c) => c.id === id)?.name ?? `Channel ${id}`
  const edit = can(me, 'schedule.edit')
  const act = (fn: () => Promise<unknown>, msg: string) => run(async () => { await fn(); await refresh() }, msg)
  return (
    <Sheet title={t} eyebrow={`${dateLong(e.scheduled_at, tz)} · ${timeOf(e.scheduled_at, tz)}`} onClose={onClose}>
      <div className="cluster">{!e.live && <Pill tone={entryTone(e)}>{entryLabel(e)}</Pill>}<span className="faint">Revision {e.rev} · {tz}</span></div>
      {e.status !== 'cancelled' && deliverySummary(e) && <strong>{deliverySummary(e)}</strong>}
      {e.note && <div className="notice warn"><Icon name="alert" size={18} /><div>{e.note}</div></div>}
      {e.live && c && (
        <div className="stack-s">
          <span className="row-title">{c.revisions.find((r) => r.rev === e.rev)?.title || c.title}</span>
          {(() => { const body = c.revisions.find((r) => r.rev === e.rev)?.body ?? ''; return body.trim() ? <p className="muted" style={{ margin: 0, whiteSpace: 'pre-wrap' }}>{body.length > 280 ? `${body.slice(0, 280)}…` : body}</p> : <span className="faint">No description.</span> })()}
          <span className="faint">Goes to {e.destinations.map(channelName).join(', ') || 'no channel yet'}. </span>
          
        </div>
      )}
      {!e.live && c?.kind === 'post' && sent && <>
        <strong>Preview · Revision {sent.rev}</strong>
        {platforms.length > 0 ? <PostPreview key={sent.rev} title={t} text={sent.body}
          versions={(sent.data?.versions ?? {}) as Partial<Record<Platform, string>>}
          mediaId={sent.media_id ?? c.media_id} at={e.scheduled_at} platforms={platforms} />
          : <p className="week-text">{sent.body}</p>}
        {e.rev !== c.latest_rev && <Notice>Revision {c.latest_rev} is newer. This preview shows the version attached to this date.</Notice>}
        {edit && can(me, 'content.write') && !c.archived_at && ['scheduled','held'].includes(e.status) && !changing && !confirm &&
          <button className="btn" onClick={() => { onClose(); go('content', { content: c.id, entry: e.id, sub: 'revise' }) }}>
            {e.rev === c.latest_rev ? 'Edit for reapproval' : 'Edit latest draft for reapproval'}
          </button>}
      </>}
      {!e.live && <div className="stack">
        <p className="eyebrow">Channels</p>
        <div className="list">
          {receiptIds.map((id) => ({ id, d: e.deliveries.find((x) => x.channel_id === id) })).map(({ id, d }) => (
            <div className="row" key={id} style={{ alignItems: 'flex-start' }}>
              <Glyph name="send" tone={d?.status === 'sent' ? 'ok' : d?.status === 'failed' || d?.status === 'unknown' ? 'bad' : ''} />
              <span className="row-main">
                <span className="row-title"><ChannelTag provider={channels.find((c) => c.id === id)?.provider} name={channelName(id)} label /></span>
                <span className="muted">{d?.website === 'draft' ? 'Draft saved in WordPress' : d?.website === 'publish' ? 'Published on your website' : d?.status === 'unknown' ? 'Check whether this post appeared' : d ? d.status[0].toUpperCase() + d.status.slice(1) : finished || e.status === 'published' ? 'No receipt' : 'Waiting'}{d?.error ? ` · ${d.error}` : ''}</span>
                {d?.url && <a href={d.url} target="_blank" rel="noreferrer">{d.website === 'draft' ? 'View draft in WordPress' : 'Open the post'}</a>}
                {edit && finished && d && (d.status === 'unknown' || d.status === 'failed') && (
                  <span className="cluster" style={{ marginTop: 6 }}>
                    {d.status === 'unknown' && <button className="btn sm" disabled={busy} onClick={() => void act(() => api.resolve(e.id, id, 'sent'), 'Marked as posted')}>It was posted</button>}
                    {d.status === 'unknown' && confirmChannel !== id
                      ? <button className="btn sm" disabled={busy} onClick={() => setConfirmChannel(id)}>It was missing</button>
                      : <>
                        {d.status === 'unknown' && <span className="faint">You checked {channelName(id)}. Sending again could create a duplicate.</span>}
                        <button className="btn sm" disabled={busy} onClick={async () => {
                          await act(() => api.resolve(e.id, id, 'resend'), `Retrying only ${channelName(id)}`)
                          setConfirmChannel(null)
                        }}>Retry this channel</button>
                        {d.status === 'unknown' && <button className="btn sm quiet" disabled={busy} onClick={() => setConfirmChannel(null)}>Cancel</button>}
                      </>}
                  </span>
                )}
              </span>
            </div>
          ))}
        </div>
      </div>}
      {edit && !e.live && finished && failed > 1 && <button className="btn primary" disabled={busy} onClick={() => void act(() => api.retryEntry(e.id), 'Trying failed channels again')}>Retry {failed} failed channels</button>}
      {edit && (e.status === 'partial' || e.status === 'failed') && !e.deliveries.some((d) => d.status === 'unknown') && (e.acknowledged_at
        ? <div className="cluster"><span className="faint">Reviewed. It no longer shows on Home.</span><button className="btn sm quiet" disabled={busy} onClick={() => void act(() => api.acknowledgeEntry(e.id, true), 'Back on Home')}>Undo</button></div>
        : <button className="btn" disabled={busy} onClick={async () => { await act(() => api.acknowledgeEntry(e.id), 'Marked as reviewed'); onClose() }}><Icon name="check" size={18} />Mark as reviewed</button>)}
      {edit && (e.status === 'scheduled' || e.status === 'held') && (changing
        ? <ChangeForm e={e} onDone={() => setChanging(false)} />
        : confirm
          ? <div className="cluster"><button className="btn danger" disabled={busy} onClick={async () => { if (await run(async () => { await api.changeEntry(e.id, { status: 'cancelled' }); await refresh(); return true }, 'Schedule cancelled')) onClose() }}>Yes, cancel it</button><button className="btn" onClick={() => setConfirm(false)}>Keep it</button></div>
          : <div className="cluster">
              <button className={e.status === 'held' ? 'btn primary' : 'btn'} onClick={() => setChanging(true)}><Icon name="edit" size={18} />{e.status === 'held' ? 'Pick a new time' : 'Change time or channels'}</button>
              <button className="btn quiet danger" onClick={() => setConfirm(true)}>{e.live ? 'Cancel this' : 'Cancel scheduled post'}</button>
            </div>)}
    </Sheet>
  )
}

/** Moves a scheduled entry, or changes where it goes. A held entry picked up at a new time goes back on the schedule. */
function ChangeForm({ e, onDone }: { e: Entry; onDone: () => void }) {
  const { me, channels: all, refresh } = useStore()
  const tz = me.org.timezone
  const providers = useLoad(() => api.providers())
  const live = new Set((providers.data ?? []).filter((p) => p.live).map((p) => p.key))
  // A live broadcast can only move to channels that take a live stream.
  const channels = all.filter((c) => !c.removed && (c.provider !== 'wordpress' || e.destinations.includes(c.id)) && (!e.live || live.has(c.provider) || e.destinations.includes(c.id)))
  const [f, setF] = useState({ at: isoToZoned(e.scheduled_at, tz), dest: e.destinations.filter((id) => channels.some((c) => c.id === id)) })
  const { busy, run } = useDo()
  return (
    <form className="stack" onSubmit={async (ev) => {
      ev.preventDefault()
      const b: Record<string, unknown> = { scheduled_at: zonedToIso(f.at, tz), destinations: f.dest }
      if (e.status === 'held') b.status = 'scheduled'
      if (await run(() => api.changeEntry(e.id, b), 'Changed')) { await refresh(); onDone() }
    }}>
      <Field label={`When (${tz})`}><input className="input" type="datetime-local" value={f.at} onChange={(ev) => setF({ ...f, at: ev.target.value })} required /></Field>
      <div className="stack-s"><span className="eyebrow">Where</span>
        {channels.map((c) => (
          <label className="check" key={c.id}>
            <input type="checkbox" checked={f.dest.includes(c.id)} onChange={(ev) => setF({ ...f, dest: ev.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) })} />
            <ChannelTag provider={c.provider} name={c.name} label />{c.status !== 'connected' && <span className="faint">login not checked</span>}
          </label>
        ))}
      </div>
      {e.live && <p className="faint">A live event already set up on a platform is taken down and set up again for the new time.</p>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || !f.at || f.dest.length === 0}>Save changes</button>
        <button type="button" className="btn" onClick={onDone}>Keep as it was</button>
      </div>
    </form>
  )
}

function ScheduleSheet({ start, onClose, onOpenEntry }: { start?: number; onClose: () => void; onOpenEntry: (entryId: number) => void }) {
  const { me, content, entries, channels: all, refresh, go } = useStore()
  const defaults: Website = { publish: false, featured: false, category: null }
  const [web, setWeb] = useState(defaults)
  const connected = all.filter((c) => !c.removed)
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const toast = useToast()
  const live = (c: { kind: string; media_id: number | null }) => c.kind === 'broadcast' && !!c.media_id
  // A live service has one place on the calendar: once it has one, it is moved there, never scheduled again.
  const placed = (id: number) => entries.find((e) => e.content_id === id && ['scheduled', 'held', 'publishing'].includes(e.status))
  // Only approved content, and only its newest approved revision: an older one would air words a person already replaced.
  const ok = content.filter((c) => !c.archived_at && c.latest_approved_rev !== null)
  const choices = ok.filter((c) => !(live(c) && placed(c.id))).map((c) => ({ key: `${c.id}:${c.latest_approved_rev}`, label: `${c.title || `Content ${c.id}`}${c.latest_approved_rev !== c.latest_rev ? ' (approved version; newer edits wait for approval)' : ''}` }))
  const already = ok.filter((c) => live(c) && placed(c.id)).map((c) => ({ c, e: placed(c.id)! }))
  const first = choices.find((x) => Number(x.key.split(':')[0]) === start)
  function prefill(key: string) {
    const c = ok.find(x => x.id === Number(key.split(':')[0]))
    const plan = c?.kind === 'post' && c.latest_rev === c.latest_approved_rev ? c.plan : null
    const at = plan?.at && Date.parse(plan.at) > Date.now() ? isoToZoned(plan.at, tz) : ''
    const series = c?.airs && 'destinations' in c.airs ? c.airs.destinations : []
    const dest = (plan?.channels ?? series).filter(id => connected.some(ch => ch.id === id &&
      (!plan || ch.status === 'connected') && (ch.provider !== 'wordpress' || c?.format === 'article')))
    return { key, at, dest, privacy: me.org.church?.default_privacy ?? 'public' }
  }
  const [f, setF] = useState(() => prefill(first?.key ?? ''))
  const [choice, number] = f.key.split(':').map(Number)
  const item = ok.find(c => c.id === choice)
  const revision = item?.revisions.find(x => x.rev === number)
  const channels = connected.filter(c => c.provider !== 'wordpress' || item?.format === 'article')
  const website = channels.some(c => c.provider === 'wordpress' && f.dest.includes(c.id))
  const isLive = (() => { const c = content.find((x) => x.id === Number(f.key.split(':')[0])); return !!c && live(c) })()
  const alreadyList = already.length > 0 && (
    <div className="stack-s">
      <span className="faint">Already on the calendar. To move one, open it and change its time instead of scheduling it again:</span>
      <div className="list">{already.map(({ c, e }) => <button type="button" key={c.id} className="row" style={{ minHeight: 0 }} onClick={() => onOpenEntry(e.id)}><Glyph name="calendar" /><span className="row-main"><span className="row-title">{c.title}</span><span className="faint">{dateLong(e.scheduled_at, tz)}, {timeOf(e.scheduled_at, tz)} · Change time</span></span><span className="chev"><Icon name="chevron" size={18} /></span></button>)}</div>
    </div>
  )
  const ready = channels.filter((c) => c.status === 'connected')
  const toYouTube = f.dest.some((id) => channels.find((c) => c.id === id)?.provider === 'youtube')
  const askPrivacy = isLive || toYouTube
  return (
    <Sheet title="Schedule" eyebrow="Approved content only" onClose={onClose}>
      {choices.length === 0 && already.length > 0 ? <div className="stack"><Notice tone="ok">Everything approved is already on the calendar.</Notice>{alreadyList}</div> : choices.length === 0 ? <div className="notice"><Icon name="alert" size={18} /><div className="stack-s"><span>Nothing is approved yet. Only approved content can be scheduled.</span><span>Uploaded a service video? Open it in Studio › Files and choose <strong>Use as a service</strong>, then have an Admin approve it.</span><span><button type="button" className="btn sm" onClick={() => { onClose(); go('library', { studio: 'files' }) }}>Open Studio</button>{' '}<button type="button" className="btn sm" onClick={() => { onClose(); go('content') }}>Review posts</button></span></div></div> : (
        <form className="stack" onSubmit={async (e) => {
          e.preventDefault()
          if (!revision?.approved || item?.latest_approved_rev !== number) { toast('The approved revision changed. Choose the post again.', 'bad'); return }
          const time = zonedToIso(f.at, tz)
          if (!time || !(Date.parse(time) > Date.now()) || isoToZoned(time, tz) !== f.at) { toast('Choose a valid future time.', 'bad'); return }
          const [id, rev] = f.key.split(':').map(Number)
          let warn: string | undefined
          if (await run(async () => { const r = await api.schedule({ content_id: id, rev, scheduled_at: time, destinations: f.dest, ...(website ? { website: web } : {}), ...(askPrivacy ? { privacy: f.privacy } : {}) }); warn = r.warnings?.[0]; return true }, 'Scheduled')) { if (warn) toast(warn, 'bad'); await refresh(); onClose() }
        }}>
          <Field label="What"><select className="select" value={f.key} onChange={(e) => { setF(prefill(e.target.value)); setWeb(defaults) }} required>
            <option value="" disabled>Choose…</option>{choices.map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}</select></Field>
          {alreadyList}
          {item?.plan?.at && item.latest_rev === number && <Notice>Suggested for {dateLong(item.plan.at, tz)} at {timeOf(item.plan.at, tz)}. Adjust the time and check the channels before confirming.</Notice>}
          <Field label={`When (${tz})`}><input className="input" type="datetime-local" value={f.at} onChange={(e) => setF({ ...f, at: e.target.value })} required /></Field>
          {askPrivacy && <Field label="Who can watch on YouTube"><select className="select" value={f.privacy} onChange={(e) => setF({ ...f, privacy: e.target.value })}><option value="public">Public</option><option value="unlisted">Unlisted (a rehearsal)</option><option value="private">Private</option></select></Field>}
          {isLive && <div className="notice"><Icon name="video" size={18} /><div>This plays its recording live. It goes on air at that time on each channel, and the checks run the day before, an hour before and 15 minutes before.</div></div>}
          <div className="stack-s"><span className="eyebrow">Where</span>
            {channels.length === 0 ? <p className="muted">Add a channel first.</p> : channels.map((c) => (
              <label className="check" key={c.id}>
                <input type="checkbox" checked={f.dest.includes(c.id)} onChange={(e) => { setF({ ...f, dest: e.target.checked ? [...f.dest, c.id] : f.dest.filter((x) => x !== c.id) }); setWeb({ ...web, publish: false }) }} />
                <ChannelTag provider={c.provider} name={c.name} label />{c.status !== 'connected' && <span className="faint">login not checked</span>}
              </label>
            ))}
          </div>
          {website && <div className="card stack">
            <div className="spread"><strong>Website article · Revision {number}</strong><Pill tone={web.publish ? 'warn' : 'ok'}>{web.publish ? 'Public' : 'Draft'}</Pill></div>
            <details><summary>Preview approved article</summary><h3>{revision?.title || item?.title}</h3><p className="week-text">{revision?.body}</p></details>
            <Field label="WordPress category ID (optional)"><input className="input" type="number" min={1} max={2147483647} placeholder="Site default" value={web.category ?? ''} onChange={e => setWeb({ ...web, category: e.target.value ? Number(e.target.value) : null })} /></Field>
            {!!(revision?.thumbnail_id || revision?.media_id || item?.media_id) && <label className="check"><input type="checkbox" checked={web.featured} onChange={e => setWeb({ ...web, featured: e.target.checked })} />Use the approved picture as the featured image</label>}
            <p className="muted">WordPress saves a draft by default. Uploaded images may have a public URL, even for a draft.</p>
            {can(me,'content.approve') && <label className="check"><input type="checkbox" checked={web.publish} onChange={e => setWeb({ ...web, publish: e.target.checked })} />Publish this version publicly at the scheduled time. Replace any changes to its WordPress draft.</label>}
          </div>}
          {ready.length < channels.length && <p className="faint">A channel must pass "Check login" before anything is sent to it.</p>}
          <p className="muted">It goes out at that time exactly as approved. If it is missed by more than 2 hours it is held for you instead.</p>
          <button className="btn primary block" disabled={busy || !f.key || !f.at || !revision?.approved || f.dest.length === 0}>{item?.kind === 'post' ? 'Confirm and schedule' : 'Schedule'}</button>
        </form>
      )}
    </Sheet>
  )
}

/** A month at a glance: services on their day, and open dates from the schedules. */
function MonthView({ dates, title, onOpen }: { dates: ReturnType<typeof useLoad<Series[]>>; title: (entry: Entry) => string; onOpen: (id: number) => void }) {
  const { me, entries, go } = useStore()
  const [editing, setEditing] = useState<{ series: Series; slot: Slot } | null>(null)
  const close = () => { setEditing(null); void dates.reload() }
  const tz = me.org.timezone
  const [offset, setOffset] = useState(0)
  const today = dayKey(new Date().toISOString(), tz)
  const [year, month] = today.split('-').map(Number)
  const base = new Date(year, month - 1 + offset, 1)
  const y = base.getFullYear(), m = base.getMonth()
  const first = new Date(y, m, 1).getDay(), days = new Date(y, m + 1, 0).getDate()
  const key = (d: number) => `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`
  type Cell = { open?: () => void; label: string; tone: Tone }
  const byDay = new Map<string, Cell[]>()
  const push = (k: string, v: Cell) => byDay.set(k, [...(byDay.get(k) ?? []), v])
  for (const e of entries.filter((x) => x.status !== 'cancelled')) {
    push(dayKey(e.scheduled_at, tz), { open: () => onOpen(e.id), label: title(e), tone: entryTone(e) || 'ok' })
  }
  for (const series of dates.data ?? []) for (const slot of series.slots.filter((q) => q.status === 'open')) {
    const open = slot.chosen ? () => go('service', { content: slot.chosen!.content_id })
      : can(me, 'schedule.edit') ? () => setEditing({ series, slot }) : undefined
    push(dayKey(slot.scheduled_at, tz), { open, label: `${slot.chosen?.title || slot.default_title || series.name} (${slot.chosen ? 'chosen' : 'open'})`, tone: 'warn' })
  }
  const cells = [...Array(first).fill(null), ...Array.from({ length: days }, (_, i) => i + 1)]
  return (
    <section className="stack">
      <div className="spread">
        <button className="btn sm" aria-label="Previous month" onClick={() => setOffset(offset - 1)}><span style={{ display: "inline-flex", transform: "rotate(180deg)" }}><Icon name="chevron" size={16} /></span></button>
        <strong className="h-card">{base.toLocaleString('en-US', { month: 'long', year: 'numeric' })}</strong>
        <button className="btn sm" aria-label="Next month" onClick={() => setOffset(offset + 1)}><Icon name="chevron" size={16} /></button>
      </div>
      <div className="month" role="grid" aria-label="Month">
        {['S', 'M', 'T', 'W', 'T', 'F', 'S'].map((d, i) => <span className="mh" key={i}>{d}</span>)}
        {cells.map((d, i) => d === null ? <span key={`b${i}`} /> : (
          <div key={d} className={`mc ${key(d) === today ? 'today' : ''}`}>
            <b className="num">{d}</b>
            {(byDay.get(key(d)) ?? []).map((v, j) => <button key={j} className={`mv ${v.tone}`} disabled={!v.open} title={v.label} onClick={v.open}>{v.label}</button>)}
          </div>
        ))}
      </div>
      <p className="faint">Open a date to prepare its title and description, or select a scheduled item to see what will air.</p>
      {editing && <SlotDetails series={editing.series} slot={editing.slot} onClose={close} onSaved={close} />}
    </section>
  )
}
