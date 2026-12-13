import { useEffect, useState } from 'react'
import { call, can, type LiveRoomData } from '../api'
import { useStore } from '../store'
import { dateShort, Field, Icon, Notice, PageHead, Pill, Section, Skeleton, timeOf, useDo, useLoad, type IconName } from '../ui'

type Scenario = { id: string; title: string; situation: string; choices: string[] }
type Receipt = { title: string; approver: string; at: string; scenario: string; note: string; reason: string; decision: string }
type Session = { scenarios: Scenario[]; history: Receipt[] }
type Note = { name: string; kind: string; at: string; stage: string; position: number | null; text: string }
type Sample = { at: string; issues: string[]; skipped: boolean; start: number | null }
const scenarios: Record<string, IconName> = { first: 'play', drop: 'channels', heartbeat: 'clock', comments: 'content', quiet: 'mic', recording: 'file', black: 'video', handoff: 'people' }
const practice = '/api/operations/practice'
const clock = (s: number) => Math.floor(s/60) + ':' + String(Math.floor(s%60)).padStart(2, '0')

function Proof({ receipt }: { receipt: Receipt }) {
  const { me } = useStore()
  const tz = me.org.timezone
  return <div className="card stack-s">
    <div className="spread"><Pill tone="ok">Simulated · 0 sends</Pill><span className="faint">{dateShort(receipt.at,tz)}, {timeOf(receipt.at,tz)}</span></div>
    <strong>{receipt.title} · {receipt.scenario}</strong>
    <p className="muted">Sample revision 1 · {receipt.approver} would approve · Alert acknowledged</p>
    <p>{receipt.decision}</p>
    <span className="muted">{receipt.reason}</span>
    {receipt.note && <div className="feedback">{receipt.note}</div>}
  </div>
}

export function PracticeScreen() {
  const { me, go } = useStore()
  const { data, reload, error } = useLoad(() => call<Session>('GET', practice))
  const [scenario, setScenario] = useState<Scenario | null>(null)
  const [stage, setStage] = useState(0)
  const [approver, setApprover] = useState(can(me, 'content.approve') ? me.name || me.email : '')
  const [title, setTitle] = useState('A Place at the Table')
  const [note, setNote] = useState('')
  const [seen, setSeen] = useState(false)
  const [retry, setRetry] = useState('')
  const [receipt, setReceipt] = useState<Receipt | null>(null)
  const { run, busy } = useDo()
  const start = (s: Scenario | null) => {
    setScenario(s); setStage(0); setNote(''); setSeen(false); setRetry(''); setReceipt(null)
    document.getElementById('main')?.scrollTo({ top: 0 })
  }
  const answer = async (decision: number) => {
    const r = await run(() => call<{ok: boolean; reason: string; receipt: Receipt}>('POST', practice,
      { title, scenario: scenario!.id, decision, approver, note, alert_seen: seen }))
    if (!r) return
    if (!r.ok) setRetry(r.reason)
    else { setReceipt(r.receipt); await reload() }
  }
  if (error) return <Notice tone="warn">{error} <button className="btn sm" onClick={reload}>Retry</button></Notice>
  if (!data) return <Skeleton />
  const problem = stage === 1 && !receipt
  return <>
    <PageHead title={scenario?.title ?? 'Rehearsal'} eyebrow={'Practice only · ' + me.org.timezone}
      lede="Use a sample service and simulated channels. No public sends, logins or provider keys.">
      {scenario && <button className="btn" onClick={() => start(null)}>All scenarios</button>}
    </PageHead>
    {!scenario ? <>
      <section className="dawn drill-banner"><p className="overline"><Icon name="shield" size={17} />Private simulator</p><h2>Practice your first service</h2>
        <div><button className="btn sunrise-action" onClick={() => start(data.scenarios[0])}>Start rehearsal<Icon name="arrow" size={17} /></button></div></section>
      <Section title="Practice an incident">
        <div className="action-grid">{data.scenarios.slice(1).map(s => <button className="action-tile" key={s.id} onClick={() => start(s)}>
          <span className="tile-icon"><Icon name={scenarios[s.id]} /></span>
          <span className="row-main"><strong>{s.title}</strong><span className="muted">{s.situation}</span></span>
          <Icon name={data.history.some(h => h.scenario === s.title) ? 'check' : 'chevron'} /></button>)}</div>
      </Section>
      {data.history.length > 0 && <Section title="Your latest practice receipts"><div className="stack">{data.history.slice(0,3).map(h => <Proof key={h.at} receipt={h} />)}</div></Section>}
    </> : receipt ? <>
      <Section title="Rehearsal receipt"><Proof receipt={receipt} /></Section>
      <div className="cluster"><button className="btn primary" onClick={() => start(null)}>Practice another scenario</button><button className="btn" onClick={() => go('today')}>Back to Home</button></div>
    </> : <>
      <div className="simulator">
        <div className="spread"><span className="overline"><Icon name="shield" size={17} />Simulation</span><strong className="num">{problem ? '12:40' : '0:00'} / 38:00</strong></div>
        <h2>{title || 'Sample service'}</h2>
        <div className="lr-bar"><i style={{ width: problem ? '33%' : '0%' }} /></div>
        <div className="cluster"><Pill tone="ok">Sample A · {problem ? 'Playing' : 'Ready'}</Pill>
          <Pill tone={problem && ['heartbeat','drop'].includes(scenario.id) ? 'warn' : 'ok'}>Sample B · {problem ? scenario.id === 'drop' ? 'Stopped' : scenario.id === 'heartbeat' ? 'Stale' : 'Playing' : 'Ready'}</Pill></div>
      </div>
      {!stage ? <div className="card stack">
        <Field label="Service title"><input className="input" value={title} maxLength={160} onChange={e => setTitle(e.target.value)} /></Field>
        <Field label="Who would approve this revision?"><input className="input" placeholder="Owner or Admin" value={approver} onChange={e => setApprover(e.target.value)} maxLength={120} /></Field>
        <p className="muted">Sample recording · Revision 1 · Private simulator</p>
        <button className="btn primary" disabled={!title.trim() || !approver.trim()} onClick={() => setStage(1)}>Simulate alert</button>
      </div> : <div className="card stack">
        <Notice tone="warn">{scenario.situation}</Notice>
        <label className="check"><input type="checkbox" checked={seen} onChange={e => setSeen(e.target.checked)} />I received the practice alert on this screen</label>
        <Field label={'Shift note' + (scenario.id === 'handoff' ? ' (required)' : ' (optional)')}><textarea className="textarea" rows={2} maxLength={800} value={note} placeholder="What happened and what to check next" onChange={e => setNote(e.target.value)} /></Field>
        <strong>What would you do next?</strong>
        {retry && <Notice tone="warn">{retry} Try again.</Notice>}
        {scenario.choices.map((v,i) => <button className="btn drill-choice" disabled={busy || !seen || (scenario.id === 'handoff' && !note.trim())} key={i} onClick={() => void answer(i)}>
          <span>{i+1}</span>{v}</button>)}
      </div>}
    </>}
  </>
}

export function nextCheck(room: LiveRoomData, failed: boolean) {
  const dests = room.destinations
  if (failed) return { title: 'Health updates paused', detail: 'Refresh status and check the existing channel before changing delivery.' }
  if (room.ended) return null
  if (room.status === 'recovery_required') return { title: 'Check each channel after restart', detail: 'Confirm the event on each channel. Resolve the existing service in Calendar.' }
  const stale = dests.find(d => d.stale)
  if (stale) return { title: stale.channel + ' · Status is stale', detail: 'Check audience playback and refresh status. A missing heartbeat alone cannot confirm an outage.', dest: stale }
  const lost = dests.find(d => d.phase === 'failed' || d.phase === 'down' || d.missing_video)
  if (lost) return { title: lost.channel + (lost.missing_video ? ' · No video reported' : ' · Connection interrupted'),
    detail: lost.phase === 'failed' ? 'Verify the event on this channel and check Plan B. Leave healthy channels running.' : 'Watch the reconnect status and verify viewer playback before intervening.', dest: lost }
  const stopped = dests.find(d => d.can_rejoin)
  if (stopped) return { title: stopped.channel + ' · Stopped', detail: 'When ready, rejoin this channel at the service clock. Other destinations keep playing.', dest: stopped }
  const delayed = dests.find(d => (d.behind_s ?? 0) > 12)
  if (delayed) return { title: delayed.channel + ' · Behind the service clock', detail: 'Compare viewer playback and the service clock. Watch for recovery.', dest: delayed }
  if (room.reader_issues?.length) return { title: 'Comments unavailable · ' + room.reader_issues.join(', '), detail: 'Check comments on the platform and review reader access. Leave playback running.' }
  return null
}

export function ShiftLog({ entryId, stage }: { entryId: number; stage: string }) {
  const { me } = useStore()
  if (!can(me, 'schedule.edit')) return null
  return <Notes key={entryId} entryId={entryId} stage={stage} />
}

function Notes({ entryId, stage }: { entryId: number; stage: string }) {
  const { me } = useStore()
  const path = '/api/operations/' + entryId
  const { data, reload, error } = useLoad(() => call<{ notes: Note[]; sample: Sample | null }>('GET', path + '/handoff'))
  const [text, setText] = useState('')
  const [kind, setKind] = useState('Handoff')
  const [problem, setProblem] = useState('')
  const { run, busy } = useDo()
  const tz = me.org.timezone
  const sample = async () => {
    try { await call('POST', path + '/signal'); setProblem(''); await reload() }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Check unavailable') }
  }
  useEffect(() => {
    if (stage !== 'live') return
    const tick = () => { if (!document.hidden) void sample() }
    tick()
    const timer = setInterval(tick,45000)
    return () => clearInterval(timer)
  }, [stage, entryId])
  const save = async () => {
    if (await run(() => call<Note>('POST', path + '/handoff', { kind,text }), 'Note saved for the team')) {
      setText(''); await reload()
    }
  }
  const s = data?.sample
  return <div className="stack">
    {['scheduled','primed','live'].includes(stage) && <div className="card stack-s">
      <div className="spread"><strong>Recording signal</strong><button className="btn sm" disabled={busy} onClick={() => void run(sample)}>Check sample</button></div>
      {problem ? <Notice tone="warn">{problem}</Notice> : s && <>
        {s.skipped ? <p>Sample skipped during a transition.</p> : s.issues.length > 0 ?
          <Notice tone="warn">{s.issues.join(' · ')}. Check the programme and viewer playback for an intentional pause or cover.</Notice> : <Pill tone="ok">No interruptions detected in sample</Pill>}
        <span className="faint">{timeOf(s.at,tz)}{s.start !== null ? ' · Recording ' + clock(s.start) : ''}</span>
      </>}
      <p className="faint">Checks up to 12 seconds of local picture and sound. Platform delivery is measured separately.</p>
    </div>}
    <details className="workspace-fold">
      <summary>Shift log · {data?.notes.length ?? 0} notes</summary>
      <div className="stack">
        {error && <Notice tone="warn">{error}</Notice>}
        <Field label="Type"><select className="select" value={kind} onChange={e => setKind(e.target.value)}><option>Handoff</option><option>Incident</option><option>Resolved</option></select></Field>
        <Field label="Team note"><textarea className="textarea" value={text} maxLength={800} rows={3} placeholder="Affected channel, action taken and next check. Keep private details out." onChange={e => setText(e.target.value)} /></Field>
        <div className="cluster"><button className="btn primary sm" disabled={busy || !text.trim()} onClick={() => void save()}>Save note</button><button className="btn sm" onClick={reload}>Refresh</button></div>
        {data?.notes.map(n => <div className="feedback" key={n.at}><strong>{n.kind} · {n.name}</strong><p>{n.text}</p><span className="faint">{dateShort(n.at,tz)}, {timeOf(n.at,tz)} · {n.stage}{n.position != null ? ' · ' + clock(n.position) : ''}</span></div>)}
      </div>
    </details>
  </div>
}
