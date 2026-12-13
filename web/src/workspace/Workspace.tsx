import { useState } from 'react'
import { can, roleLabel } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Glyph, Icon, PageHead, Pill, Section, Sheet, timeOf, useLoad, type IconName } from '../ui'
import { Learning } from './Learning'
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
  if (writer) items.unshift(['spark', 'Weekly studio', 'Turn one recording into a week of posts, clips, graphics and study notes.', () => go('week')])
  if (can(me, 'schedule.edit')) items.push(['calendar', 'Plan a service', 'Set a date and prepare words, even before a recording arrives.', () => go('services', { schedule: true })])
  items.push(['image', 'Design a thumbnail', 'Open the studio with your saved looks and templates.', () => go('library', { studio: 'templates' })])
  if (can(me, 'content.approve')) items.push(['library', 'Teaching archive', 'Release a recording with transcript search, captions, an article or podcast.', () => go('teaching')])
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
    <Learning />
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
