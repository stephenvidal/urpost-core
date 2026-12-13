import { useEffect, useRef, useState } from 'react'
import { can } from '../api'
import { useStore } from '../store'
import { eta, sendFile, type Progress } from '../upload'
import { Icon, Notice } from '../ui'
import './RecordingUpload.css'

/** The same cancellable, resumable upload for an open date or the undated service wizard. */
export function RecordingUpload({ busy, onBusy, onUploaded, allowAudio = false }: {
  busy: boolean; onBusy: (active: boolean) => void; onUploaded: (mediaId: number) => Promise<unknown>; allowAudio?: boolean
}) {
  const { me } = useStore()
  const [progress, setProgress] = useState<Progress | null>(null)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const abort = useRef<AbortController | null>(null)
  useEffect(() => () => abort.current?.abort(), [])
  if (!can(me, 'library.write')) return null

  const upload = async (file: File) => {
    if (abort.current || busy) return
    const ctrl = new AbortController()
    abort.current = ctrl
    onBusy(true)
    setName(file.name)
    setError('')
    setProgress({ sent: 0, total: file.size, rate: 0 })
    try {
      const media = await sendFile(file, 'recording', setProgress, ctrl.signal)
      if (ctrl.signal.aborted) return
      setProgress(null)
      await onUploaded(media.id)
    } catch (e) {
      if (!ctrl.signal.aborted) setError(e instanceof Error ? e.message : String(e))
    } finally {
      abort.current = null
      setProgress(null)
      onBusy(false)
    }
  }
  const pct = progress && Math.round(100 * progress.sent / Math.max(progress.total, 1))
  return (
    <div className="wz-upload">
      <b>Upload a new recording</b>
      {progress ? (
        <>
          <span className="faint">{name} · {pct}% {progress.retrying ? '· Reconnecting…' : eta(progress)}</span>
          <div className="wz-bar" role="progressbar" aria-label="Upload" aria-valuenow={pct ?? 0}><i style={{ width: `${pct}%` }} /></div>
          <button type="button" className="btn sm quiet" onClick={() => abort.current?.abort()}>Cancel upload</button>
        </>
      ) : (
        <>
          {error && <Notice tone="warn">{error}</Notice>}
          <span className="faint">Keep this open while it uploads. A dropped connection will retry automatically.</span>
          <label className="btn"><Icon name="upload" size={18} />Choose a file
            <input type="file" accept={allowAudio ? 'video/*,audio/*,.mkv,.mov,.mp3,.m4a' : 'video/*,.mkv,.mov'} hidden disabled={busy}
              onChange={(e) => { const file = e.target.files?.[0]; if (file) void upload(file); e.target.value = '' }} />
          </label>
        </>
      )}
    </div>
  )
}
