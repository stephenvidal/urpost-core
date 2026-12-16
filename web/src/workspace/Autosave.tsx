import { useEffect, useRef, useState } from 'react'
import { call, type PlanBody, type Platform } from '../api'
import { useUnsaved } from '../nav'

type Form = { kind: string; media_id: string; title: string; body: string }
type Draft = Form & { plan: PlanBody; versions: Partial<Record<Platform, string>>; use_default: boolean; suggest_time?: boolean }
export type Snapshot = { version: number; value: Partial<Draft>; updated_at: string | null }
const path = '/api/workspace/draft'
export const readDraft = () => call<Snapshot>('GET', path)

/** Serialize writes and drain them on close. Creating a post consumes the same version in its transaction. */
export function useAutosave(initial: Snapshot, input: Draft) {
  const value = JSON.stringify(input)
  const state = useRef({ version: initial.version, saved: value, pending: Promise.resolve(), stop: false })
  const [saved, setSaved] = useState(value)
  const [error, setError] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [hasCopy, setHasCopy] = useState(!!initial.value.kind)
  useUnsaved(saved !== value)
  function flush() {
    const s = state.current
    const task = s.pending.then(async () => {
      if (s.stop || s.saved === value) return s.version
      const result = await call<Snapshot>('PUT', path, { version: s.version, ...input })
      s.saved = value
      setError('')
      setSaved(value)
      setHasCopy(true)
      return s.version = result.version
    })
    s.pending = task.then(() => undefined, e => setError(e instanceof Error ? e.message : 'Autosave failed'))
    return task
  }
  useEffect(() => {
    if (value === saved) return
    const id = setTimeout(() => void flush().catch(() => {}), 650)
    return () => clearTimeout(id)
  }, [value, saved])
  async function discard(close: () => void) {
    const s = state.current
    s.stop = true
    await s.pending
    try {
      await call<Snapshot>('DELETE', path + '?version=' + s.version)
      close()
    } catch (e) {
      s.stop = false
      setError(e instanceof Error ? e.message : 'Could not discard')
    }
  }
  function status(close: () => void) {
    return <div className="spread" role="status">
      {error ? <span className="muted">Couldn’t autosave. {error} <button type="button" className="link-btn" onClick={() => void flush().catch(() => {})}>Retry</button>
        {' '}<button className="link-btn" type="button" onClick={close}>Leave local edits</button></span>
        : <span className="faint">{saved !== value ? 'Saving privately…' : hasCopy ? 'Saved privately · Resume on any device' : 'Autosaves privately as you type'}</span>}
      {hasCopy && (confirm ? <span className="cluster"><button className="btn sm danger" type="button" onClick={() => void discard(close)}>Confirm discard</button>
        <button type="button" className="btn sm" onClick={() => setConfirm(false)}>Keep</button></span>
        : <button type="button" className="link-btn" onClick={() => setConfirm(true)}>Discard</button>)}
    </div>
  }
  return { status, flush, error }
}
