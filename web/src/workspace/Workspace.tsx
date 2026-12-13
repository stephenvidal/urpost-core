import { useState } from 'react'
import { can, roleLabel } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, timeOf, useLoad, type IconName } from '../ui'
import { LastReach } from '../screens/Today'
import { readDraft } from './Autosave'

declare global { interface Window { __URPOST_DEMO__?: boolean } }

/** The preview wrapper alone supplies example accounts. Production never exposes a sign-in shortcut. */
export function DemoTools() {
  const [open, setOpen] = useState(false)
  const { me, go } = useStore()
  if (!window.__URPOST_DEMO__) return null
  return <>
    <button className="sample-tag" onClick={() => setOpen(true)} aria-label="Explore demo roles"><Icon name="shield" size={15} />Demo<span> · No sends</span></button>
    {open && <Sheet title="Explore the workspace" eyebrow="Private demo" onClose={() => setOpen(false)}>
      <p className="muted">Sample church · {roleLabel(me.role)}. Changes stay in this demo. No live publishing, paid calls or outbound mail. Use sample details only.</p>
      <div className="list">{[
        ['owner', 'Jordan Ellis', 'Approve revisions and manage the church'],
        ['producer', 'Naomi Taylor', 'Plan services and prepare recordings'],
        ['contributor', 'Micah Reed', 'Write posts and leave feedback']
      ].map(([role, name, detail]) => <a key={role} className="row" href={'/_demo/' + role}>
        <Glyph name="people" /><span className="row-main"><span className="row-title">{name} · {roleLabel(role)}</span><span className="muted">{detail}</span></span>
        <Icon name={me.role === role ? 'check' : 'chevron'} /></a>)}</div>
      <button className="btn primary" onClick={() => { setOpen(false); go('practice') }}>Rehearse a service</button>
    </Sheet>}
  </>
}

type Action = [IconName, string, string, () => void]

export function ActionGrid({ items }: { items: Action[] }) {
  return <div className="action-grid">{items.map(([icon, label, detail, act]) =>
    <button className="action-tile" key={label} onClick={act}>
      <span className="tile-icon"><Icon name={icon} size={24} /></span>
      <span className="row-main"><strong>{label}</strong><span className="muted">{detail}</span></span>
      <Icon name="chevron" size={17} />
    </button>)}</div>
}

export function CreateScreen() {
  const { me, go, content } = useStore()
  const writer = can(me, 'content.write')
  const draft = useLoad(() => writer ? readDraft() : Promise.resolve(null))
  const items: Action[] = []
  if (writer) items.push(['compose', draft.data?.value.kind ? 'Resume draft' : 'New post', draft.data?.value.title || 'Write a message or adapt its wording for each channel.', () => go('content', { sub: 'new' })])
  if (can(me, 'jobs.create')) items.push(['spark', 'From a recording', 'Use a transcript to make posts, articles and clips.', () => go('content', { waiting: true })])
  if (can(me, 'schedule.edit')) items.push(['calendar', 'Plan a service', 'Set a date and prepare words, even before a recording arrives.', () => go('services', { schedule: true })])
  items.push(['image', 'Design a thumbnail', 'Open the studio with your saved looks and templates.', () => go('library', { studio: 'templates' })])
  const working = content.filter(c => !c.archived_at && !c.revisions.at(-1)?.approved).slice(0, 4)
  return <>
    <PageHead title="Create" eyebrow={me.org.name} lede="Start with a message, a recording or a date.">
      <button className="btn" onClick={() => go('content')}><Icon name="content" size={18} />Posts</button>
      <button className="btn" onClick={() => go('library')}><Icon name="studio" size={18} />Studio</button>
    </PageHead>
    <ActionGrid items={items} />
    {working.length > 0 && <Section title="Continue working">
      <div className="list">{working.map(c => <button key={c.id} className="row" onClick={() => go(c.kind === 'broadcast' && c.media_id ? 'service' : 'content', { content: c.id })}>
        <Glyph name={c.kind === 'broadcast' ? 'video' : 'content'} /><span className="row-main"><span className="row-title">{c.title}</span><span className="muted">Revision {c.latest_rev} · {dateShort(c.revisions.at(-1)!.created_at, me.org.timezone)}</span></span>
        <Pill tone="warn">Draft</Pill><Icon name="chevron" size={18} /></button>)}</div>
    </Section>}
    <Section title="Resources"><div className="cluster">
      <button className="btn" onClick={() => go('library', { studio: 'files' })}><Icon name="library" size={18} />Files</button>
      <button className="btn" onClick={() => go('library', { studio: 'brand' })}>Brand kit</button>
      <button className="btn" onClick={() => go('library', { studio: 'voice' })}>Brand voice</button>
    </div></Section>
  </>
}

export function InsightsScreen() {
  const { me, entries, go, content } = useStore()
  const receipts = entries.filter(e => ['published', 'partial', 'failed'].includes(e.status))
    .sort((a, b) => b.scheduled_at.localeCompare(a.scheduled_at))
  const count = (state: string) => receipts.reduce((n, e) => n + e.deliveries.filter(d => d.status === state).length, 0)
  return <>
    <PageHead title="Insights" eyebrow={me.org.name} lede="Check what reached each channel and what needs a closer look." />
    <LastReach />
    <Section title="Delivery history">
      <div className="metric-grid">{[[receipts.filter(e => e.live).length, 'Services'], [count('sent'), 'Confirmed sends'], [count('unknown'), 'Unconfirmed'], [count('failed'), 'Failed sends']].map(([v, title]) =>
        <div key={title}><b className="num">{v}</b><span className="muted">{title}</span></div>)}</div>
    </Section>
    {receipts.length ? <Section title="Recent receipts">
      <div className="list">{receipts.slice(0, 8).map(e => <button className="row" key={e.id} onClick={() => go('services', { entry: e.id })}>
        <Glyph name={e.live ? 'channels' : 'send'} /><span className="row-main"><span className="row-title">{content.find(c => c.id === e.content_id)?.revisions.find(r => r.rev === e.rev)?.title || 'Revision ' + e.rev}</span>
        <span className="muted">{dateShort(e.scheduled_at, me.org.timezone)} · {timeOf(e.scheduled_at, me.org.timezone)}</span></span>
        <Pill tone={e.status === 'published' ? 'ok' : 'warn'}>{e.status}</Pill><Icon name="chevron" /></button>)}</div>
    </Section> : <Empty icon="insights" title="Waiting for your first delivery">When a channel returns a receipt, you can inspect it here.</Empty>}
  </>
}

export function PracticeScreen() {
  const { me, go } = useStore()
  const [step, setStep] = useState(0)
  const [name, setName] = useState(can(me, 'content.approve') ? me.name || me.email : '')
  const [title, setTitle] = useState('A place at the table')
  const [time] = useState(new Date().toISOString())
  return <>
    <PageHead title="Rehearsal" eyebrow="Practice only" lede="Walk through a service without connecting a channel." />
    <Notice>Simulation · Nothing will be sent. No channel login or AI key is needed.</Notice>
    <div className="card stack">
      <span className="eyebrow">{step === 3 ? 'Rehearsal receipt' : `Step ${step + 1} of 3`} · {me.org.timezone}</span>
      <h2 className="h-card">{['Prepare the sample', 'Check this version', 'Test the alert', 'Practice complete'][step]}</h2>
      {step === 0 ? <>
        <Field label="Service title"><input className="input" value={title} onChange={e => setTitle(e.target.value)} maxLength={160} /></Field>
        <Field label="Who would approve?"><input className="input" placeholder="Owner or Admin" value={name} onChange={e => setName(e.target.value)} maxLength={120} /></Field>
      </> : <>
        <strong>{title} · Revision 1</strong>
        <p className="muted">Sample recording · Private simulator · {name} would approve</p>
      </>}
      {step === 1 && <p>Check the recording, the audience and the words together. A later edit would need its own approval.</p>}
      {step === 2 && <Notice tone="warn">Practice alert received on this screen. A live channel would still need its own delivery check.</Notice>}
      {step === 3 && <>
        <Pill tone="ok">Simulated · 0 public sends</Pill>
        <p>Started {dateShort(time, me.org.timezone)} at {timeOf(time, me.org.timezone)} · Sample revision checked · Local alert acknowledged.</p>
      </>}
      <div className="cluster">
        {step < 3 ? <button className="btn primary" disabled={!name.trim() || !title.trim()} onClick={() => setStep(step + 1)}>{['Check sample', 'Simulate alert', 'Acknowledge and finish'][step]}</button>
          : <button className="btn primary" onClick={() => go('today')}>Back to Home</button>}
        {step > 0 && <button className="btn" onClick={() => setStep(0)}>Start over</button>}
      </div>
    </div>
  </>
}
