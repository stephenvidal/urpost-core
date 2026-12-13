import { useCallback, useRef, useState } from 'react'
import { ApiError, api, type Series, type Slot } from '../api'
import { useStore } from '../store'
import { dateLong, Field, Icon, Notice, Sheet, timeOf, useDo, useToast } from '../ui'
import './SlotDetails.css'

export const prepared = (slot: Slot) => !!(slot.prefill_title || slot.prefill_description || slot.prefill_speaker)

/** Each field can use the schedule or a one-date override. Saving never pins an untouched default. */
export function SlotDetails({ series, slot: initial, onClose, onSaved }: {
  series: Series; slot: Slot; onClose: () => void; onSaved: () => void
}) {
  const { me } = useStore()
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const toast = useToast()
  const [slot, setSlot] = useState(initial)
  const [newer, setNewer] = useState<Slot | null>(null)
  const [discard, setDiscard] = useState(false)
  const [speaker, setSpeaker] = useState(slot.prefill_speaker || '')
  const [title, setTitle] = useState(slot.default_title || '')
  const [description, setDescription] = useState(slot.description || '')
  const [conflict, setConflict] = useState('')
  const baseTitle = (slot.prefill_title ? slot.schedule_title : slot.default_title) || ''
  const baseDescription = (slot.prefill_description ? slot.schedule_description : slot.description) || ''
  // A later schedule change can make an existing date override identical to the new default.
  // Opening or editing the other field must not silently remove that override.
  const override = (value: string, base: string, original?: string | null) => {
    const text = value.trim()
    return text && (text === original || text !== base.trim()) ? text : null
  }
  const nextTitle = override(title, baseTitle, slot.prefill_title)
  const nextDescription = override(description, baseDescription, slot.prefill_description)
  const changedTitle = nextTitle !== (slot.prefill_title ?? null)
  const changedDescription = nextDescription !== (slot.prefill_description ?? null)
  const changed = changedTitle || changedDescription || speaker.trim() !== (slot.prefill_speaker ?? '')
  const pending = useRef({ changed, busy })
  pending.current = { changed, busy }
  const close = useCallback(() => {
    if (pending.current.busy) return
    if (pending.current.changed) setDiscard(true)
    else onClose()
  }, [onClose])
  const reconcile = (saved: Slot, keepEdits: boolean) => {
    // Refresh untouched fields either way. An explicit save with the new key is still required to write.
    if (!keepEdits || !changedTitle) setTitle(saved.default_title ?? '')
    if (!keepEdits || !changedDescription) setDescription(saved.description ?? '')
    if (!keepEdits || speaker.trim() === (slot.prefill_speaker ?? '')) setSpeaker(saved.prefill_speaker ?? '')
    setSlot(saved); setNewer(null); setConflict(''); setDiscard(false)
  }
  const hasDefault = !!(baseTitle || baseDescription)
  const reset = () => { setTitle(''); setDescription(''); setSpeaker('') }
  return (
    <Sheet title="Service details" eyebrow={series.name} onClose={close}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        if (!changed || busy || newer || discard) return
        setConflict('')
        const saved = await run(async () => {
          try { return await api.saveSlotDetails(slot, nextTitle, nextDescription, speaker.trim() || null) }
          catch (err) {
            if (err instanceof ApiError && err.status === 409) {
              const current = (await api.series()).find((s) => s.id === series.id && s.active)
              const fresh = current?.slots.find((x) => x.id === slot.id)
              if (fresh && fresh.status === 'open' && !fresh.chosen && fresh.details_key !== slot.details_key) {
                setNewer(fresh)
                return null
              }
              setConflict(err.message)
              return null
            }
            throw err
          }
        })
        if (saved) { toast('Saved for this date'); onSaved() }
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
          <Field label="Guest speaker (optional)"><input className="input" maxLength={200} value={speaker} placeholder={series.default_speaker || 'Name'} onChange={e => setSpeaker(e.target.value)} /></Field>
          <Field label="Description"><textarea className="textarea" rows={6} maxLength={5000} value={description} placeholder={baseDescription || 'What can people expect?'} onChange={(e) => setDescription(e.target.value)} /></Field>
          <div className="slot-meta faint"><span>{nextDescription ? 'Just this date' : baseDescription ? 'From schedule' : 'Optional'}</span><span>{description.length}/5000</span></div>
        </div>
        {hasDefault && <p className="faint">Clear a field to use its schedule default.</p>}
        {(nextTitle || nextDescription || speaker) && <div><button className="btn quiet sm" type="button" onClick={reset}>{hasDefault ? 'Use schedule defaults' : 'Clear details'}</button></div>}
        {conflict && <Notice tone="warn">{conflict}</Notice>}
        {newer && <Notice tone="warn"><div className="stack-s" role="alert">
          <b>This date changed while you were editing.</b>
          <span>Saved for {dateLong(newer.scheduled_at, tz)}, {timeOf(newer.scheduled_at, tz)}</span>
          {newer.speaker && <span>Speaker · {newer.speaker}</span>}
          <strong>{newer.default_title || 'No title'}</strong>
          <span className="slot-saved">{newer.description || 'No description'}</span>
          <span>Keep your edits to the fields you changed, then check the result before saving.</span>
          <div className="cluster">
            <button type="button" className="btn sm" onClick={() => reconcile(newer, true)}>Keep my edits</button>
            <button type="button" className="btn sm" onClick={() => reconcile(newer, false)}>Use saved details</button>
          </div>
        </div></Notice>}
        {discard ? <div className="stack-s" role="alert">
          <b>Discard your changes to this date?</b>
          <div className="cluster">
            <button autoFocus type="button" className="btn" onClick={() => setDiscard(false)}>Keep editing</button>
            <button type="button" className="btn danger" onClick={onClose}>Discard changes</button>
          </div>
        </div> : <div className="cluster">
          <button type="submit" className="btn primary" disabled={!changed || busy || !!newer}>Save for this date</button>
          <button type="button" className="btn" disabled={busy} onClick={close}>Cancel</button>
        </div>}
      </form>
    </Sheet>
  )
}
