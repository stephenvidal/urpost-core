import { useEffect, useState } from 'react'
import { api, can, type LiveDest, type LiveRoomData } from '../api'
import { useStore } from '../store'
import { TitleHelp, ChannelTag, Empty, Icon, Pill, Section, Skeleton, useDo, type Tone } from '../ui'
import { PlanBSheet } from './PlanB'
import { LiveCommentsCard } from './LiveComments'
import { ReachStats } from './ServiceTabs'
import { nextCheck, ShiftLog } from '../workspace/Operations'
import './LiveRoom.css'

/** The control room's one read. Polls every few seconds while a service is on air, slowly otherwise. */
export function useLiveRoom() {
  const [room, setRoom] = useState<LiveRoomData | null | undefined>(undefined)
  const [error, setError] = useState('')
  const [bump, setBump] = useState(0)
  const onAir = !!room && !room.ended
  useEffect(() => {
    let off = false
    const read = async () => {
      try { const r = await api.liveRoom(); if (!off) { setRoom(r.broadcast); setError('') } }
      catch (e) { if (!off) setError(e instanceof Error ? e.message : String(e)) }
    }
    void read()
    const t = window.setInterval(() => void read(), onAir ? 4000 : 30_000)
    return () => { off = true; window.clearInterval(t) }
  }, [onAir, bump])
  return { room, error, reload: () => setBump((n) => n + 1) }
}

export const mmss = (s: number) => {
  const n = Math.max(0, Math.round(s))
  return n >= 3600 ? `${Math.floor(n / 3600)}:${String(Math.floor(n % 3600 / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}` : `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`
}

const PHASE: Record<string, { label: string; tone: Tone }> = {
  up: { label: 'On air', tone: 'live' }, down: { label: 'Reconnecting', tone: 'warn' }, pending: { label: 'Starting', tone: 'warn' },
  stopped: { label: 'Stopped', tone: '' }, done: { label: 'Ended', tone: 'ok' }, failed: { label: 'Not on air', tone: 'bad' },
  ended: { label: 'Ended', tone: 'ok' }, primed: { label: 'Ready', tone: '' }, live: { label: 'On air', tone: 'live' },
}

/** A bar on Home while a service is on air (or just finished), leading to the control room. */
export function OnAirBar() {
  const { go, me } = useStore()
  const { room } = useLiveRoom()
  if (!room || !can(me, 'schedule.edit') && !can(me, 'content.approve')) return null
  return (
    <button className={`onair ${room.ended ? 'done' : ''}`} onClick={() => go('live')}>
      <Pill tone={room.ended ? 'ok' : 'live'}>{room.ended ? 'Ended' : 'On air'}</Pill>
      <b className="clip">{room.title}</b>
      <span className="faint">{room.position_s != null ? mmss(room.position_s) : ''}</span>
      <span className="go">Control room<Icon name="chevron" size={16} /></span>
    </button>
  )
}

export function LiveRoomScreen() {
  const { go, me, refresh } = useStore()
  const { room, error, reload } = useLiveRoom()
  const edit = can(me, 'schedule.edit')
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const [planB, setPlanB] = useState(false)

  if (room === undefined) return <><h1 className="h-page">Control room</h1>{error ? <p className="muted">{error}</p> : <Skeleton rows={3} />}</>
  if (room === null) {
    return (
      <>
        <h1 className="h-page"><TitleHelp text="Control room" topic="live" /></h1>
        <Empty icon="video" title="Nothing is on air" action={<button className="btn primary" onClick={() => go('practice')}><Icon name="shield" size={17} />Rehearse an incident</button>}>When a service goes live, health for each platform, a running log and an End early button show here. It opens on its own from Home.</Empty>
      </>
    )
  }
  const priority = nextCheck(room, !!error)
  const pct = room.duration_s && room.position_s != null ? Math.min(100, room.position_s / room.duration_s * 100) : 0
  const act = (fn: () => Promise<unknown>, done: string) => void run(async () => { await fn(); reload() }, done)
  return (
    <>
      <header className="page-head">
        <div>
          <p className="eyebrow"><Pill tone={room.ended ? 'ok' : 'live'}>{room.ended ? 'Ended' : room.status === 'recovery_required' ? 'Needs you' : 'On air'}</Pill></p>
          <h1 className="h-page">{room.title}</h1>
        </div>
      </header>

      <section className="card lr-clock" aria-label="Service clock">
        <span className="lr-time num">{room.position_s != null ? mmss(room.position_s) : '0:00'}</span>
        <span className="muted"> of {room.duration_s ? mmss(room.duration_s) : '…'}</span>
        <div className="lr-bar" role="progressbar" aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}><i style={{ width: `${pct}%` }} /></div>
        {!room.ended && <p className="faint">It ends by itself when the recording ends.</p>}
      </section>

      {priority && <section className="card stack-s" role="alert">
        <span className="eyebrow">Check next</span><strong>{priority.title}</strong>
        <p className="muted">{priority.detail}</p>
        <div className="cluster">
          {priority.dest?.watch_url && <a className="btn sm" target="_blank" rel="noreferrer" href={priority.dest.watch_url}>Check playback</a>}
          {room.status === 'recovery_required' ? <button className="btn primary sm" onClick={() => go('services', { entry: room.entry_id })}>Open service</button>
            : <button className="btn sm" onClick={reload}>Refresh status</button>}
          {priority.dest && <button className="btn sm" onClick={() => document.getElementById('dest-' + priority.dest.channel_id)?.scrollIntoView({ block: 'center' })}>Find channel</button>}
        </div>
      </section>}

      <Section title="Destinations" count={room.destinations.length}>
        <div className="lr-dests">
          {room.destinations.map((d) => <DestCard key={d.channel_id} d={d} edit={edit && !error && room.can_control} busy={busy}
            onStop={() => act(() => api.stopDestination(room.entry_id, d.channel_id), `${d.channel} stopped`)}
            onRejoin={() => act(() => api.rejoinDestination(room.entry_id, d.channel_id), `${d.channel} rejoining`)} />)}
        </div>
      </Section>

      <ShiftLog entryId={room.entry_id} stage={room.status} />
      <Section title="Reach">
        <div className="card lr-reach"><ReachStats key={`${room.entry_id}:${room.ended}`} entryId={room.entry_id} live={!room.ended} room /></div>
      </Section>

      <LiveCommentsCard onAir={!room.ended} />

      <Section title="What happened" count={room.log.length || undefined}>
        {room.log.length === 0 ? <p className="muted">Nothing yet. Drops, recoveries and what people do show here in plain words.</p> : (
          <div className="card lr-log">
            {room.log.map((l) => (
              <div key={l.id} className={l.tone}><time className="num">{l.t != null ? mmss(l.t) : ''}</time><span>{l.text}</span></div>
            ))}
          </div>
        )}
      </Section>

      {room.ended ? (
        <section className="card lr-done">
          <h2>Done</h2>
          <p className="muted">The receipt is on the service. Posts from it can be drafted now.</p>
          <div className="cluster">
            <button className="btn primary" onClick={() => go('content', { makePosts: room.id })}><Icon name="spark" size={18} />Make posts from this</button>
            <button className="btn" onClick={() => go('services', { entry: room.entry_id })}>See the receipt</button>
          </div>
        </section>
      ) : edit && room.can_control && (confirm ? (
        <section className="card lr-confirm" role="alertdialog" aria-label="End for everyone">
          <b>End for everyone now?</b>
          <p className="muted">Every destination stops and its event closes. Viewers see the replay. This can't be undone.</p>
          <div className="cluster">
            <button className="btn" onClick={() => setConfirm(false)}>Keep it on air</button>
            <button className="btn danger solid" disabled={busy} onClick={() => void run(async () => { await api.stopBroadcast(room.entry_id); setConfirm(false); reload(); await refresh() }, 'Ending')}>End for everyone</button>
          </div>
        </section>
      ) : (
        <div className="cluster"><button className="btn danger" onClick={() => setConfirm(true)}>End early…</button><button className="btn" onClick={() => setPlanB(true)}><Icon name="alert" size={18} />Plan B</button></div>
      ))}
      {planB && <PlanBSheet entryId={room.entry_id} onClose={() => setPlanB(false)} />}
    </>
  )
}

function DestCard({ d, edit, busy, onStop, onRejoin }: { d: LiveDest; edit: boolean; busy: boolean; onStop: () => void; onRejoin: () => void }) {
  const p = PHASE[d.phase] ?? { label: d.phase, tone: '' as Tone }
  const bad = d.phase === 'down' || d.phase === 'failed'
  return (
    <div id={'dest-' + d.channel_id} className={`card lr-dest ${bad ? 'bad' : ''}`}>
      <div className="row-flex">
        <ChannelTag provider={d.provider} name={d.channel} size={24} />
        <Pill tone={p.tone}>{p.label}</Pill>
      </div>
      <div className={`lr-stats ${typeof d.viewers === 'number' || typeof d.peak_viewers === 'number' ? 'four' : ''}`}>
        {(typeof d.viewers === 'number' || typeof d.peak_viewers === 'number') && <div><b className="num">{d.viewers ?? '–'}</b><span>watching{typeof d.peak_viewers === 'number' ? ` · ${d.peak_viewers} most` : ''}</span></div>}
        <div><b className="num">{d.drops}</b><span>drop{d.drops === 1 ? '' : 's'}</span></div>
        <div><b className="num">{d.off_air_s} s</b><span>off air</span></div>
        <div><b className="num">{d.behind_s ?? 0} s</b><span>behind clock</span></div>
      </div>
      {d.stale && <p className="faint">Health last saved over a minute ago.</p>}
      {(d.summary || d.error) && d.phase !== 'up' && <p className="muted">{d.summary || d.error}</p>}
      <div className="cluster">
        {edit && !d.stale && d.can_rejoin && <button className="btn sm" disabled={busy} onClick={onRejoin}>Rejoin at the service clock</button>}
        {edit && !d.stale && d.can_stop && <button className="btn sm danger" disabled={busy} onClick={onStop}>Stop this one</button>}
        {d.watch_url && <a className="btn sm quiet" href={d.watch_url} target="_blank" rel="noreferrer">Watch<Icon name="chevron" size={16} /></a>}
      </div>
    </div>
  )
}
