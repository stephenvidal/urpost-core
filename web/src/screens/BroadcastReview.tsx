import { useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import { Field, Notice, useDo } from '../ui'

type Match = { where: string; before: string; after: string }

export function BroadcastReview({ name, change }: { name: string; change: (value: string) => void }) {
  const { me, content } = useStore()
  const preset = /realms of revelation|\br\.?o\.?r\.?e\b/i.test(me.org.name)
  const [old, setOld] = useState(preset ? 'The Way of Holiness Broadcast' : '')
  const [rows, show] = useState<Match[] | null>(null)
  const { busy, run } = useDo()
  const review = () => void run(async () => {
    const [files, schedules] = await Promise.all([api.library(), api.series()])
    const words = old.trim().replace(/^the\s+/i, '').split(/\s+/).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
    const pattern = new RegExp('(?:\\bthe\\s+)?' + words.join('[\\s_-]+'), 'gi')
    const matches: Match[] = []
    function inspect(where: string, before: string) {
      const after = before.replace(pattern, () => name.trim())
      if (after !== before) matches.push({ where, before, after })
    }
    for (const item of content) {
      const latest = item.revisions.at(-1)
      if (!latest) continue
      inspect('Title · ' + item.id, item.title)
      inspect('Description · ' + item.id, latest.body)
    }
    for (const file of files) inspect('Library · ' + file.id, file.title)
    for (const schedule of schedules) inspect('Schedule · ' + schedule.id, schedule.name)
    show(matches)
  })
  return <div className="stack-s">
    <Field label="Broadcast lettering (optional)">
      <input className="input" maxLength={48} value={name} disabled={busy} onChange={e => { show(null); change(e.target.value) }} />
    </Field>
    {preset && !name && <div><button type="button" className="btn sm" onClick={() => change('R.O.R.E OF GOD Broadcast')}>Preview R.O.R.E OF GOD Broadcast</button></div>}
    {name.trim() && <div style={{ background: 'radial-gradient(ellipse at left,#594033,#172e42,#080f20)', color: '#fff4d8', padding: '2em 1em', textAlign: 'center', borderRadius: 14, overflowWrap: 'anywhere' }}>
      <strong style={{ font: 'bold 1.55rem Georgia,serif' }}>{name.trim().replace(/\s+broadcast$/i, '').toUpperCase()}</strong>
      {/\s+broadcast$/i.test(name.trim()) && <div style={{ fontSize: 12, fontWeight: 700, color: '#f4cd88', letterSpacing: '.36em', marginTop: 8 }}>BROADCAST</div>}
    </div>}
    <small>Saving applies the name to future vertical clips and cinematic service renders. Existing publications stay live.</small>
    <details><summary>Review replacements</summary>
      <div className="stack-s">
        <Field label="Previous broadcast name"><input className="input" maxLength={100} disabled={busy} value={old} onChange={e => { show(null); setOld(e.target.value) }} /></Field>
        <div><button className="btn sm" type="button" onClick={review} disabled={busy || !name.trim() || !old.trim()}>Find and preview</button></div>
        {rows && <Notice>{rows.length} suggested changes. Checked loaded post and service text, library titles and schedule names. Embedded lettering and external channels need a separate review. Saving church details leaves these items unchanged.</Notice>}
        {rows?.map(r => <div key={r.where} className="card pad stack-s" style={{ overflowWrap: 'anywhere' }}>
          <b>{r.where}</b><del className="muted">{r.before}</del><span style={{ whiteSpace: 'pre-wrap' }}>{r.after}</span>
          <button className="btn sm" type="button" onClick={() => void run(async () => { await navigator.clipboard.writeText(r.after) }, 'Replacement copied')}>Copy replacement</button>
        </div>)}
      </div>
    </details>
  </div>
}
