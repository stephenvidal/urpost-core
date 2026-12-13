import { useEffect, useState } from 'react'
import { api, can } from '../api'
import { useStore } from '../store'
import { ChannelTag, Icon, Notice, Sheet, Skeleton, useDo, useLoad, useToast } from '../ui'
import { clockAt } from './Blackouts'

const STEPS: [string, string][] = [
  ['urPost warns you first', 'Pre-flight runs the day before, an hour before and 15 minutes before. A separate free check outside the server alerts the team if it goes quiet for 3 minutes.'],
  ['Check the approved copy', 'Download and play it ahead of time. If it changes, discard the old copy and download it again.'],
  ['Go live by hand', 'Upload and Premiere it in YouTube Studio, or stream it from the church PC with OBS.'],
  ['Tell urPost it went out', 'Mark each channel "Sent by hand" so the receipt is honest and urPost never starts the same service again.'],
]

/** If urPost can't go live: everything to do it by hand, and the one honest receipt. Never touches a service already on air. */
export function PlanBSheet({ entryId, onClose }: { entryId: number | null; onClose: () => void }) {
  const { me, refresh } = useStore()
  const kit = useLoad(() => (entryId ? api.planB(entryId) : Promise.resolve(null)))
  const toast = useToast()
  const { busy, run } = useDo()
  const [picked, setPicked] = useState<number[]>([])
  const [url, setUrl] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [preparing, setPreparing] = useState(false)
  const k = kit.data
  const reload = kit.reload
  useEffect(() => {
    if (!preparing || !k?.can_prepare) return
    const timer = window.setInterval(() => { void reload() }, 5000)
    const stop = window.setTimeout(() => setPreparing(false), 60000)
    return () => { window.clearInterval(timer); window.clearTimeout(stop) }
  }, [preparing, k?.can_prepare, reload])
  const copy = async () => {
    try { await navigator.clipboard.writeText(k?.copy ?? ''); toast('Copied the title and description') } catch { toast('Couldn\'t copy. Select the text and copy it.', 'bad') }
  }
  return (
    <Sheet title="Plan B" eyebrow="If urPost can't go live" onClose={onClose}>
      <div className="stack">
        <p className="muted">Rehearse the handoff before you need it.</p>
        <ol className="planb-steps">{STEPS.map(([t, d]) => <li key={t}><b>{t}</b><span className="muted">{d}</span></li>)}</ol>
        {!entryId ? <Notice>Open Plan B from a service to get its words, thumbnail and recording.</Notice> : !k ? (kit.error ? <Notice tone="bad">{kit.error}</Notice> : <Skeleton rows={3} />) : (
          <>
            <section className="card planb-kit">
              <h3>{k.title}</h3>
              <span className="faint">Approved revision {k.rev} · {k.privacy}</span>
              <pre className="planb-copy">{k.description || '(no description)'}</pre>
              <div className="cluster">
                <button className="btn" onClick={() => void copy()}><Icon name="copy" size={18} />Copy for Plan B</button>
                {k.thumbnail && <a className="btn" href={k.thumbnail.download}>Thumbnail</a>}
                {k.recording && (k.recording.offloaded ? <span className="faint">Recording is on the NAS. Bring it back from the Library first.</span> : <a className="btn" href={k.recording.download}>{k.recording.composite ? 'Approved video' : 'Recording'}</a>)}
              </div>
              {k.recording_issue && <Notice tone="warn">{k.recording_issue}</Notice>}
              {k.can_prepare && can(me, 'schedule.edit') && <div><button className="btn sm" disabled={busy || preparing}
                onClick={() => void run(async () => { await api.preparePlanB(k.entry_id); setPreparing(true); await kit.reload() })}>{preparing ? 'Preparing…' : 'Prepare approved files'}</button></div>}
              {k.recording?.composite && <p className="faint">The file is assembled from the approved running order when you download it. Check the start, sound and ending before using it.</p>}
              {!!k.blackouts?.length && <p className="faint">Hidden in the recording · {k.blackouts.map((b) => `${clockAt(b.start_s)}–${clockAt(b.end_s)}`).join(', ')}</p>}
              {!k.thumbnail && <p className="faint">No thumbnail was chosen for this service.</p>}
            </section>
            {!k.can_mark ? <Notice tone="warn">{k.why_not}</Notice> : can(me, 'schedule.edit') && (
              <section className="card planb-kit">
                <h3>Tell urPost it went out</h3>
                <div className="stack-s">
                  {k.channels.map((c) => (
                    <label key={c.id} className="cluster" style={{ cursor: 'pointer' }}>
                      <input type="checkbox" checked={picked.includes(c.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, c.id] : picked.filter((x) => x !== c.id))} />
                      <ChannelTag provider={c.provider} name={c.name} size={20} />
                    </label>
                  ))}
                </div>
                <input className="input" placeholder="Link to the live video (optional)" value={url} onChange={(e) => setUrl(e.target.value)} />
                {confirm ? (
                  <div className="stack-s">
                    <p className="muted">urPost will not broadcast this service at all, and this can't be undone. Only do it if it is going out by hand.</p>
                    <div className="cluster">
                      <button className="btn" onClick={() => setConfirm(false)}>Not yet</button>
                      <button className="btn primary" disabled={busy || !picked.length} onClick={() => void run(async () => { await api.sentByHand(k.entry_id, picked, url, k.rev); await refresh(); onClose() }, 'Recorded as sent by hand')}>Yes, it went out by hand</button>
                    </div>
                  </div>
                ) : <div><button className="btn primary" disabled={!picked.length} onClick={() => setConfirm(true)}>Mark as sent by hand</button></div>}
              </section>
            )}
          </>
        )}
      </div>
    </Sheet>
  )
}
