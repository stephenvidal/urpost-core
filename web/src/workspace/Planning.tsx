import { useState } from 'react'
import { call, type Series } from '../api'
import { useStore } from '../store'
import { dateLong, Field, Icon, Notice, Pill, Sheet, timeOf, useDo } from '../ui'

export type Template = Omit<Series, 'tagged' | 'slots' | 'active' | 'one_date'>
export const getTemplates = () => call<Template[]>('GET', '/api/series/templates')

export function Planning({ schedule, reload }: { schedule: Series; reload: () => void }) {
  const [dialog, setDialog] = useState<'template' | 'weeks' | null>(null)
  const [name, setName] = useState(schedule.name)
  const { busy, run } = useDo()
  const save = async () => {
    if (await run(() => call<Template>('POST', '/api/series/' + schedule.id + '/templates', { name }), 'Template added to New schedule')) setDialog(null)
  }
  return <>
    <div className="cluster">
      {schedule.active && !schedule.one_date && schedule.slots.some(x => x.status === 'open' && !x.chosen) &&
        <button className="btn sm" onClick={() => setDialog('weeks')}><Icon name="calendar" size={17} />Plan several dates</button>}
      <button className="btn sm" onClick={() => setDialog('template')}><Icon name="copy" size={17} />Save as template</button>
    </div>
    {dialog === 'template' && <Sheet title="Save as template" eyebrow={schedule.name} onClose={() => setDialog(null)}>
      <p className="muted">Keep this schedule’s timing, channels, privacy, recording cadence, thumbnail look, running order and follow-up plan. Individual dates and recording choices stay here.</p>
      <Field label="Template name"><input className="input" value={name} maxLength={100} onChange={e => setName(e.target.value)} /></Field>
      <button className="btn primary" disabled={busy || !name.trim()} onClick={() => void save()}>Save template</button>
    </Sheet>}
    {dialog === 'weeks' && <Batch schedule={schedule} close={() => { setDialog(null); reload() }} />}
  </>
}

type Idea = { title: string; description: string }
function Batch({ schedule, close }: { schedule: Series; close: () => void }) {
  const { me } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [theme, setTheme] = useState('')
  const [ideas, setIdeas] = useState<Idea[]>([])
  const [check, setCheck] = useState(false)
  const [weeks, setWeeks] = useState(() => schedule.slots.filter(x => x.status === 'open' && !x.chosen && +new Date(x.scheduled_at) > Date.now())
    .map(slot => ({ slot, title: slot.prefill_title ?? '', description: slot.prefill_description ?? '', speaker: slot.prefill_speaker ?? '' })))
  const change = (i: number, patch: Partial<Idea & { speaker: string }>) => setWeeks(weeks.map((w,j) => i === j ? { ...w, ...patch } : w))
  const changed = weeks.filter(w => w.title !== (w.slot.prefill_title ?? '') || w.speaker !== (w.slot.prefill_speaker ?? '') || w.description !== (w.slot.prefill_description ?? ''))
  const submit = async () => {
    const body = { weeks: changed.map(({ slot, ...fields }) => ({ slot_id: slot.id, expected_key: slot.details_key, ...fields })) }
    if (await run(() => call<unknown[]>('PUT', '/api/series/' + schedule.id + '/weeks', body), 'Dates updated together')) close()
  }
  const inspire = async () => {
    const result = await run(() => call<{ weeks: Idea[] }>('POST', '/api/workspace/topics', { theme, count: weeks.length }))
    if (result) setIdeas(result.weeks)
  }
  return <Sheet title={check ? 'Review exceptions' : 'Plan several dates'} eyebrow={schedule.name} onClose={close}>
    <p className="muted">Only these open dates change. Blank fields follow the schedule. No recording or approval is created.</p>
    {!check && <details className="workspace-fold">
      <summary><Icon name="spark" size={18} />Suggest a series with AI</summary>
      <div className="stack-s">
        <Field label="Theme"><input className="input" value={theme} maxLength={300} placeholder="Making room for each other" onChange={e => setTheme(e.target.value)} /></Field>
        <p className="faint">Uses the church’s writing provider and monthly allowance. Only your theme, number of dates and approved voice are shared. Choose which ideas to keep.</p>
        <button className="btn sm" disabled={busy || theme.trim().length < 3} onClick={() => void inspire()}>Suggest topics</button>
      </div>
    </details>}
    {(check ? changed : weeks).map((w,i) => <section key={w.slot.id} className="card stack-s">
      <div className="spread"><strong>{dateLong(w.slot.scheduled_at, tz)}</strong><Pill>{timeOf(w.slot.scheduled_at, tz)}</Pill></div>
      {check ? <>
        <b>{w.title || schedule.default_title || 'Use the recording title'}</b>
        <span>{w.speaker || schedule.default_speaker || 'No speaker specified'}</span>
        <p className="muted">{w.description || schedule.default_description || 'No description'}</p>
      </> : <>
        {ideas[i] && <Notice><div className="stack-s"><b>{ideas[i].title}</b><span>{ideas[i].description}</span>
          <button className="btn sm" onClick={() => change(i, ideas[i])}>Use suggestion</button></div></Notice>}
        <Field label="Title"><input className="input" value={w.title} maxLength={100} placeholder={w.slot.schedule_title || schedule.name} onChange={e => change(i, { title: e.target.value })} /></Field>
        <Field label="Guest speaker"><input className="input" value={w.speaker} maxLength={200} placeholder={schedule.default_speaker || 'Optional'} onChange={e => change(i, { speaker: e.target.value })} /></Field>
        <Field label="Description"><textarea className="textarea" rows={2} placeholder={schedule.default_description || 'Optional'} maxLength={5000} value={w.description} onChange={e => change(i, { description: e.target.value })} /></Field>
      </>}
    </section>)}
    <div className="cluster">
      {check && <button className="btn" onClick={() => setCheck(false)}>Back</button>}
      <button className="btn primary" disabled={!changed.length || busy} onClick={() => check ? void submit() : setCheck(true)}>{check ? 'Save' : 'Review'} {changed.length} date{changed.length === 1 ? '' : 's'}</button>
    </div>
  </Sheet>
}
