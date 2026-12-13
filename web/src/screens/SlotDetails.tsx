import { useState } from 'react'
import { api, type Series, type Slot } from '../api'
import { useStore } from '../store'
import { dateLong, Field, Icon, Notice, Sheet, timeOf, useDo } from '../ui'
import './SlotDetails.css'

export const prepared = (slot: Slot) => !!(slot.prefill_title || slot.prefill_description)

/** Each field can use the schedule or a one-date override. Saving never pins an untouched default. */
export function SlotDetails({ series, slot, onClose, onSaved }: {
  series: Series; slot: Slot; onClose: () => void; onSaved: () => void
}) {
  const { me } = useStore()
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const [title, setTitle] = useState(slot.default_title || '')
  const [description, setDescription] = useState(slot.description || '')
  const [conflict, setConflict] = useState('')
  const baseTitle = (slot.prefill_title ? slot.schedule_title : slot.default_title) || ''
  const baseDescription = (slot.prefill_description ? slot.schedule_description : slot.description) || ''
  const override = (value: string, base: string) => value.trim() === base.trim() ? null : value.trim() || null
  const nextTitle = override(title, baseTitle)
  const nextDescription = override(description, baseDescription)
  const changed = nextTitle !== (slot.prefill_title ?? null) || nextDescription !== (slot.prefill_description ?? null)
  const hasDefault = !!(baseTitle || baseDescription)
  const reset = () => { setTitle(baseTitle); setDescription(baseDescription) }
  return (
    <Sheet title="Service details" eyebrow={series.name} onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        if (!changed || busy) return
        const saved = await run(async () => {
          try { return await api.saveSlotDetails(slot, nextTitle, nextDescription) }
          catch (err) { setConflict(err instanceof Error ? err.message : String(err)); throw err }
        }, 'Saved for this date')
        if (saved) onSaved()
      }}>
        <div className="slot-date">
          <Icon name="calendar" size={22} />
          <span className="stack-s"><b>{dateLong(slot.scheduled_at, tz)}</b><span>{timeOf(slot.scheduled_at, tz)} ({tz})</span></span>
        </div>
        <p className="muted">Prepare the words for this date only. They’ll be ready when you add the recording. An Admin still approves the service.</p>
        <div className="stack-s">
          <Field label="Title"><input className="input" maxLength={100} value={title} placeholder={baseTitle || 'Give this service a title'} onChange={(e) => setTitle(e.target.value)} /></Field>
          <div className="slot-meta faint"><span>{nextTitle ? 'Just this date' : baseTitle ? 'From schedule' : 'Optional'}</span><span>{title.length}/100</span></div>
        </div>
        <div className="stack-s">
          <Field label="Description"><textarea className="textarea" rows={6} maxLength={5000} value={description} placeholder={baseDescription || 'What can people expect?'} onChange={(e) => setDescription(e.target.value)} /></Field>
          <div className="slot-meta faint"><span>{nextDescription ? 'Just this date' : baseDescription ? 'From schedule' : 'Optional'}</span><span>{description.length}/5000</span></div>
        </div>
        {hasDefault && <p className="faint">Clear a field to use its schedule default.</p>}
        {(nextTitle || nextDescription) && <div><button className="btn quiet sm" type="button" onClick={reset}>{hasDefault ? 'Use schedule defaults' : 'Clear details'}</button></div>}
        {conflict && <Notice tone="warn">{conflict}</Notice>}
        <div className="cluster">
          <button type="submit" className="btn primary" disabled={!changed || busy}>Save for this date</button>
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
        </div>
      </form>
    </Sheet>
  )
}
