import { BroadcastReview } from './BroadcastReview'
import { useState } from 'react'
import { api, can, type Church } from '../api'
import { useStore } from '../store'
import { Field, Notice, PageHead, Section, useDo } from '../ui'

const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
const zones = (current: string): string[] => {
  let all: string[] = []
  try { all = (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf('timeZone') } catch { /* older browser */ }
  return all.includes(current) ? all : [current, ...all]
}

/** The words and times the rest of the app starts from. Set once; every placeholder, schedule form and template reads it. */
export function ChurchScreen() {
  const { me, reloadMe } = useStore()
  const c = me.org.church
  const edit = can(me, 'library.settings')
  const { busy, run } = useDo()
  const [f, setF] = useState<Omit<Church, 'saved'> & { name: string; timezone: string }>({ ...c, name: me.org.name, timezone: me.org.timezone })
  const set = <K extends keyof typeof f>(k: K, v: (typeof f)[K]) => setF({ ...f, [k]: v })
  const save = () => void run(async () => { await api.saveChurch(f); await reloadMe() }, 'Church details saved')
  const day = (k: 'service_day' | 'study_day') => <select className="select" disabled={!edit} value={f[k]} onChange={(e) => set(k, Number(e.target.value))}>{DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</select>
  return (
    <>
      <PageHead title="Church details" lede="Set these once. New schedules, thumbnails and example text start from them, so nothing assumes a day or a name that isn't yours." />
      {!c.saved && <Notice>Not saved yet, so urPost is using neutral wording. Check each line and save.</Notice>}
      <Section title="Your church">
        <div className="stack">
          <Field label="Church name"><input className="input" disabled={!edit} maxLength={200} value={f.name} onChange={(e) => set('name', e.target.value)} /></Field>
          {edit && <BroadcastReview name={f.broadcast_name ?? ""} change={value => set("broadcast_name", value)} />}
          <Field label="Time zone"><select className="select" disabled={!edit} value={f.timezone} onChange={(e) => set('timezone', e.target.value)}>{zones(f.timezone).map((z) => <option key={z}>{z}</option>)}</select></Field>
          <Field label="Usual speaker (shown on thumbnails until a service names one)"><input className="input" disabled={!edit} maxLength={120} value={f.speaker} placeholder="Pastor Jane Smith" onChange={(e) => set('speaker', e.target.value)} /></Field>
        </div>
      </Section>
      <Section title="Main service">
        <div className="stack">
          <Field label="What you call it"><input className="input" disabled={!edit} maxLength={80} value={f.service_name} onChange={(e) => set('service_name', e.target.value)} /></Field>
          <Field label="Day">{day('service_day')}</Field>
          <Field label={`Time (${f.timezone})`}><input className="input" type="time" disabled={!edit} value={f.service_time} onChange={(e) => set('service_time', e.target.value)} /></Field>
        </div>
      </Section>
      <Section title="Midweek study">
        <div className="stack">
          <Field label="What you call it"><input className="input" disabled={!edit} maxLength={80} value={f.study_name} onChange={(e) => set('study_name', e.target.value)} /></Field>
          <Field label="Day">{day('study_day')}</Field>
          <Field label={`Time (${f.timezone})`}><input className="input" type="time" disabled={!edit} value={f.study_time} onChange={(e) => set('study_time', e.target.value)} /></Field>
        </div>
      </Section>
      <Section title="Ministry preferences">
        <div className="stack">
          <p className="faint">These choices apply to future suggestions. Your team can see them and relevant preferences go to your AI provider. Leave out confidential details. Clear a field and save to forget it.</p>
          {([['writing_direction', 'Writing style and preferred language'], ['teaching_guidance', 'Teaching and Scripture guidelines'],
            ['retired_words', 'Names and phrases to avoid, one per line'], ['design_direction', 'Layout, lettering and color direction']] as const).map(([key, label]) =>
              <Field key={key} label={label}><textarea className="textarea" rows={3} disabled={!edit} maxLength={1200} value={f[key] ?? ''} onChange={e => set(key, e.target.value)} /></Field>)}
          <strong>Starting mix for Prepare my week</strong>
          {([['service_mix', 'Main service', 'balanced'], ['study_mix', 'Bible study', 'teaching'], ['special_mix', 'Special events', 'outreach']] as const).map(([key, label, fallback]) =>
            <Field key={key} label={label}><select className="select" disabled={!edit} value={f[key] ?? fallback} onChange={e => set(key, e.target.value)}>
              <option value="balanced">Balanced week</option><option value="teaching">Deeper study</option><option value="outreach">Outreach</option>
            </select></Field>)}
        </div>
      </Section>
      <Section title="When you schedule something new">
        <Field label="Who can watch by default"><select className="select" disabled={!edit} value={f.default_privacy} onChange={(e) => set('default_privacy', e.target.value)}><option value="public">Public</option><option value="unlisted">Unlisted (only people with the link)</option><option value="private">Private</option></select></Field>
        <p className="faint">These only fill in a new form. A schedule that already exists keeps what it has, and you can change any of it for one week.</p>
      </Section>
      {edit ? <div><button className="btn primary" disabled={busy || !f.name.trim() || !f.service_name.trim() || !f.study_name.trim()} onClick={save}>Save church details</button></div> : <p className="muted">Only an owner or admin changes these.</p>}
    </>
  )
}
