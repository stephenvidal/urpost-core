import { useState } from 'react'
import { api, type Content, type Slot } from '../api'
import { useStore } from '../store'
import { dateLong, useLoad } from '../ui'
import './SlotDetails.css'

type Editor = { title: string; description: string; onTitle: (value: string) => void; onDesc: (value: string) => void }

/** Suggestions are local to the open editor. Each field can be copied or undone independently. */
export function PreparedWords({ slot, title, description, onTitle, onDesc, includeDefaults }: Editor & {
  slot: Slot; includeDefaults: boolean
}) {
  const { me } = useStore()
  const [beforeTitle, rememberTitle] = useState<string | null>(null)
  const [beforeDesc, rememberDesc] = useState<string | null>(null)
  const savedTitle = includeDefaults ? slot.default_title : slot.prefill_title
  const savedDesc = includeDefaults ? slot.description : slot.prefill_description
  const offerTitle = savedTitle && savedTitle !== title
  const offerDesc = savedDesc && savedDesc !== description
  const undoTitle = beforeTitle !== null && title === savedTitle
  const undoDesc = beforeDesc !== null && description === savedDesc
  if (!offerTitle && !offerDesc && !undoTitle && !undoDesc) return null
  return (
    <div className="wz-ai">
      <b>Prepared for {dateLong(slot.scheduled_at, me.org.timezone)}</b>
      {offerTitle && <span className="slot-saved">{savedTitle}</span>}
      {offerDesc && <p className="slot-saved">{savedDesc}</p>}
      <div className="cluster">
        {offerTitle && <button type="button" className="btn sm" onClick={() => { rememberTitle(title); onTitle(savedTitle) }}>Use prepared title</button>}
        {offerDesc && <button type="button" className="btn sm" onClick={() => { rememberDesc(description); onDesc(savedDesc) }}>Use prepared description</button>}
        {undoTitle && <button type="button" className="btn sm" onClick={() => { onTitle(beforeTitle); rememberTitle(null) }}>Undo prepared title</button>}
        {undoDesc && <button type="button" className="btn sm" onClick={() => { onDesc(beforeDesc); rememberDesc(null) }}>Undo prepared description</button>}
      </div>
    </div>
  )
}

/** Keep the scheduler's copy available even when the chosen recording originally kept its own words. */
export function LinkedWords({ c, ...editor }: Editor & { c: Content }) {
  const at = c.airs
  const series = useLoad(() => at && ['waiting', 'scheduled', 'held'].includes(at.state) ? api.series() : Promise.resolve([]))
  if (!at || !Array.isArray(series.data)) return null
  for (const s of series.data) {
    const slot = s.slots.find((x) => {
      if (!('at' in at) || Date.parse(at.at) !== Date.parse(x.scheduled_at)) return false
      if (at.state === 'waiting') return x.id === at.slot_id && x.chosen?.content_id === c.id
      return (at.state === 'scheduled' || at.state === 'held') && x.entry_id === at.entry_id
    })
    if (slot) return <PreparedWords key={slot.id} slot={slot} includeDefaults={!!s.one_date} {...editor} />
  }
  return null
}
