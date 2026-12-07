import { useState } from 'react'
import { api, can, type Content, type RecFile } from '../api'
import { useStore } from '../store'
import { bytes, dateShort, Icon, Notice, Pill, useDo, useLoad } from '../ui'

/** 3616.4 -> "1:00:16", 87 -> "1:27". */
export const hms = (s: number) => {
  const t = Math.round(s), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), sec = t % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`
}

const aboutMinutes = (s: number) => (s >= 90 ? `about ${Math.round(s / 60)} minutes` : `about ${Math.round(s)} seconds`)

function fileLine(f: RecFile, tz: string) {
  return [f.duration_s != null ? hms(f.duration_s) : null, bytes(f.size), f.created_at ? `added ${dateShort(f.created_at, tz)}` : null].filter(Boolean).join(' · ')
}

/** Which recording a live service airs, a warning when the streambox feed it came from has gaps, and a way to swap in
 *  another library video (the box's own SD-card copy). The swap is the next revision: words, title and thumbnail stay,
 *  and an Admin approves it like any other change. */
export function RecordingPanel({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const tz = me.org.timezone
  const st = useLoad(() => api.recording(c.id))
  const { busy, run } = useDo()
  const [open, setOpen] = useState(false)
  const [pick, setPick] = useState<number | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const v = st.data
  if (!v) return null
  const replaced = v.airing
  const feed = v.feed
  const skips = !replaced && feed && feed.missing_s >= 5
  const choose = async (mediaId: number, msg: string) => {
    const r = await run(() => api.replaceRecording(c.id, mediaId), msg)
    if (r) { setProblem(r.format_problem); setOpen(false); setPick(null); await st.reload(); await refresh() }
  }
  return (
    <div className="stack-s" data-testid="recording-panel">
      <span className="eyebrow">Recording</span>
      <div className="list">
        <div className="row">
          <span className="row-main">
            <span className="row-title" style={{ overflowWrap: 'anywhere' }}>{(replaced ?? v.original).title}</span>
            <span className="faint">{fileLine(replaced ?? v.original, tz)}</span>
            {replaced ? <span><Pill tone={v.approved ? 'ok' : 'warn'}>{v.approved ? 'Replaced' : 'Replacement, not approved'}</Pill></span> : null}
          </span>
          {!replaced && skips ? <Pill tone="warn">Skips</Pill> : null}
        </div>
      </div>
      {replaced && <span className="faint">It replaces the feed recording “{v.original.title}” ({fileLine(v.original, tz)}){v.approved ? '.' : `. Until revision ${v.rev} is approved, the approved version still airs.`}</span>}
      {skips && (
        <Notice tone="warn">
          This recording skips. {feed.drops ? `The feed from the streambox broke ${feed.drops} time${feed.drops === 1 ? '' : 's'} while it came in` : 'The feed from the streambox broke while it came in'}, so {aboutMinutes(feed.missing_s)} of the service never arrived.
          {' '}If the box saved its own copy (on its SD card), upload it in Studio › Files and choose it here.
        </Notice>
      )}
      {skips && feed.gaps.length > 0 && (
        <details><summary className="faint" style={{ cursor: 'pointer' }}>Where it skips ({feed.gaps.length})</summary>
          <ul className="muted" style={{ margin: '6px 0 0', paddingLeft: 18 }}>{feed.gaps.map((g, i) => <li key={i}>At {hms(g.at)}: {Math.round(g.missing_s)} s missing</li>)}</ul>
        </details>
      )}
      {problem && <Notice tone="bad">{problem}</Notice>}
      {can(me, 'content.write') && !open && (
        <div className="cluster">
          <button className="btn sm" onClick={() => setOpen(true)}><Icon name="video" size={16} />Replace the recording</button>
          {replaced && <button className="btn sm quiet" disabled={busy} onClick={() => void choose(v.original.id, `Saved as revision ${v.rev + 1}: the feed recording`)}>Go back to the feed recording</button>}
        </div>
      )}
      {open && (
        <div className="stack-s" data-testid="replace-chooser">
          {v.choices.length === 0
            ? <Notice>No other video is in the library yet. Upload the box's own recording in Studio › Files, then come back here.</Notice>
            : <div className="list">
                {v.choices.map((f) => (
                  <label key={f.id} className="row" style={{ cursor: f.offloaded ? 'default' : 'pointer', opacity: f.offloaded ? 0.6 : 1 }}>
                    <input type="radio" name={`rec-${c.id}`} checked={pick === f.id} disabled={f.offloaded} onChange={() => setPick(f.id)} />
                    <span className="row-main">
                      <span className="row-title" style={{ overflowWrap: 'anywhere' }}>{f.title}</span>
                      <span className="faint">{fileLine(f, tz)}{f.used_by_another ? ' · another service uses it' : ''}{f.offloaded ? ' · on the NAS, bring it back first' : ''}</span>
                    </span>
                  </label>
                ))}
              </div>}
          <p className="muted">The title, description and thumbnail stay. It becomes revision {v.rev + 1} and needs an Admin's approval; until then the approved version airs. The date stays the same.</p>
          {v.blackouts > 0 && <Notice tone="warn">This service has {v.blackouts} blackout{v.blackouts === 1 ? '' : 's'} set by time in the current recording. Check {v.blackouts === 1 ? 'it' : 'them'} after the swap: the times in the new recording can be different.</Notice>}
          <div className="cluster">
            <button className="btn primary sm" disabled={busy || pick == null} onClick={() => pick != null && void choose(pick, `Saved as revision ${v.rev + 1}. Approve it to air the new recording`)}>Use this recording</button>
            <button className="btn sm" onClick={() => { setOpen(false); setPick(null) }}>Cancel</button>
          </div>
        </div>
      )}
    </div>
  )
}
