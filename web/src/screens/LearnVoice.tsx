import { useEffect, useState } from 'react'
import { api, can, type Content, type LearnOffer } from '../api'
import { useStore } from '../store'
import { Icon, useDo, useToast } from '../ui'

const PLATFORM = [['facebook', 'Facebook'], ['instagram', 'Instagram'], ['youtube', 'YouTube']] as const

/** After a person changes a draft urPost wrote: what the change suggests about the voice ("You shortened this. Keep posts
 *  short?"). Ticking one puts it in the brand voice draft; nothing is learned until an Admin approves that version. */
export function LearnFromEdit({ c }: { c: Content }) {
  const { go } = useStore()
  const toast = useToast()
  const [offer, setOffer] = useState<LearnOffer | null>(null)
  const [picked, setPicked] = useState<string[]>([])
  const { busy, run } = useDo()
  const last = c.revisions[c.revisions.length - 1]
  useEffect(() => {
    let on = true
    void api.learnOffer(c.id).then((o) => { if (on) { setOffer(o); setPicked(o.suggestions.filter((s) => s.id !== 'example').slice(0, 1).map((s) => s.id)) } }).catch(() => undefined)
    return () => { on = false }
  }, [c.id, last.rev])
  if (!offer || offer.done || !offer.can || offer.suggestions.length === 0) return null
  const first = offer.suggestions.find((s) => s.id !== 'example')
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]))
  return (
    <div className="learn" role="region" aria-label="Learn from your edit">
      <Icon name="spark" size={20} />
      <div className="stack-s">
        <strong>{first ? `${first.detail} ${first.label}?` : 'You changed the draft. Keep your version as an example?'}</strong>
        <span className="faint">Pick what to keep. It goes into a brand voice draft, so later drafts write this way once an Admin approves it.</span>
        <div className="stack-s">
          {offer.suggestions.map((s) => (
            <label className="check" key={s.id}>
              <input type="checkbox" checked={picked.includes(s.id)} onChange={() => toggle(s.id)} />
              <span><span>{s.label}</span><span className="faint"> · {s.detail}</span></span>
            </label>
          ))}
        </div>
        <div className="cluster">
          <button className="btn sm primary" disabled={busy || picked.length === 0} onClick={async () => {
            const r = await run(() => api.learnApply(c.id, picked))
            if (r) { setOffer({ ...offer, done: true }); toast(`Brand voice draft: ${r.changed.join(', ')}. An Admin approves it in Brand voice.`) }
          }}>Keep {picked.length > 1 ? `these ${picked.length}` : 'this'}</button>
          <button className="btn sm quiet" disabled={busy} onClick={async () => { if (await run(() => api.learnDismiss(c.id))) setOffer({ ...offer, done: true }) }}>Not now</button>
          <button className="btn sm quiet" onClick={() => go('brand')}>Open Brand voice</button>
        </div>
      </div>
    </div>
  )
}

const REASONS: [string, string][] = [
  ['formal', 'Too formal'], ['casual', 'Too casual'], ['long', 'Too long'], ['short', 'Too short'], ['hype', 'Too much hype'],
  ['words', "Words we don't use"], ['facts', "Says something that isn't true"],
]

/** Thumbs-down on a draft urPost wrote. Its words are kept, with why, as "not our voice" in the brand voice draft. */
export function NotLikeUs({ c }: { c: Content }) {
  const { me } = useStore()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [reasons, setReasons] = useState<string[]>([])
  const [note, setNote] = useState('')
  const [platform, setPlatform] = useState('facebook')
  const [done, setDone] = useState(false)
  const { busy, run } = useDo()
  if (!can(me, 'brand.write')) return null
  if (done) return <span className="faint">Kept as “doesn't sound like us” in the brand voice draft. An Admin approves it in Brand voice.</span>
  if (!open) return <div><button className="btn sm quiet" onClick={() => setOpen(true)}><span aria-hidden="true">👎</span> Doesn't sound like us</button></div>
  return (
    <div className="stack-s">
      <span className="row-title">What's off?</span>
      <div className="cluster">
        {REASONS.map(([k, label]) => (
          <button key={k} type="button" className="chip" aria-pressed={reasons.includes(k)} onClick={() => setReasons((r) => (r.includes(k) ? r.filter((x) => x !== k) : [...r, k]))}>{label}</button>
        ))}
      </div>
      <input className="input" value={note} maxLength={120} placeholder="Anything else (optional)" onChange={(e) => setNote(e.target.value)} aria-label="Anything else" />
      <div className="cluster">
        <select className="select" aria-label="Where it was for" value={platform} onChange={(e) => setPlatform(e.target.value)}>{PLATFORM.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        <button className="btn sm primary" disabled={busy || (reasons.length === 0 && !note.trim())} onClick={async () => {
          if (await run(() => api.notLikeUs({ content_id: c.id, reasons, note, platform }))) { setDone(true); toast('Added to the brand voice draft') }
        }}>Tell urPost</button>
        <button className="btn sm quiet" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      <span className="faint">Later drafts are told not to write like this, once an Admin approves the brand voice draft.</span>
    </div>
  )
}
