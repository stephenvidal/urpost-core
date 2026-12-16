import { useState } from 'react'
import { api, can } from '../api'
import { useStore } from '../store'
import { useDo } from '../ui'

/** Only a reviewed direction can become a church-wide setting. No transcript or prompt history. */
export function Remember({ value, field }: { value: string; field: 'writing_direction' | 'design_direction' }) {
  const { me, reloadMe } = useStore()
  const [open, show] = useState(false)
  const { run, busy } = useDo()
  const before = me.org.church[field]
  const next = value.trim()
  if (!can(me, 'library.settings') || !next || before === next) return null
  if (!open) return <button type="button" className="link-btn" onClick={() => show(true)}>Remember this direction…</button>
  return <div className="stack-s">
    <strong>Save for everyone in this church?</strong>
    {before && <small>Replaces “{before}”</small>}
    <span>{next}</span>
    <small>This preference will be sent with future AI requests. Change or clear it in Church details.</small>
    <div className="cluster">
      <button type="button" className="btn sm" disabled={busy} onClick={() => void run(async () => {
        await api.saveChurch({ [field]: next }); await reloadMe(); show(false)
      }, 'Ministry preference saved')}>Save preference</button>
      <button type="button" className="btn sm" disabled={busy} onClick={() => show(false)}>Cancel</button>
    </div>
  </div>
}
