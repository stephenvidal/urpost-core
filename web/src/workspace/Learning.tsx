import { useState } from 'react'
import { call, can } from '../api'
import { useStore } from '../store'
import { dateShort, Field, Glyph, Icon, Notice, Pill, Section, Sheet, Skeleton, useDo, useLoad } from '../ui'

type Reading = { title: string; at: string; entry: number; views: number }
type Idea = { name: string; question: string; method: string; rule: string }
type Group = { id: string; series: string; channel: string; before: number; recent: number; rows: Reading[]; difference: number; percentage: number | null }
type Result = 'helpful' | 'uncertain' | 'stop'
type Trial = {
  version: number; title: string; series: string; owner: string; question: string; method: string; channel: string
  observation: string; target?: string; outcome?: Result; note?: string; proposed?: number; suggested: string; rule?: string
}
type Hour = { hour: number; days: number; median: number }
export type Timing = { channel: number; kind: string; name: string; best: Hour; next: Hour }
type Report = { post_times?: { measured: number; missing: number; rows: Timing[] }; groups: Group[]; count: number; ideas: Idea[]; experiments: Trial[] }
const url = '/api/insights'
const experiments = url + '/experiments'
const labels: Record<Result,string> = { helpful: 'Helped', uncertain: 'Unclear', stop: 'Stop here' }

export function LearningReminder() {
  const { go, me } = useStore()
  const { data } = useLoad(() => call<{ active: Trial | null }>('GET', url + '/current'))
  const t = data?.active
  if (!t) return null
  return <div className="list"><button className="row" onClick={() => go('insights')}>
    <Glyph name="insights" /><span className="row-main"><span className="row-title">{t.title}</span>
      <span className="muted">Team experiment · {t.series}{t.target && ' · ' + dateShort(t.target, me.org.timezone)}</span>
    </span><Icon name="chevron" /></button></div>
}

function Comparison({ group: g }: { group: Group }) {
  const [selected, setSelected] = useState(5)
  const { go, me } = useStore()
  const max = Math.max(1, ...g.rows.map(x => x.views))
  const value = g.rows[selected]
  return <div className="card stack comparison">
    <div className="spread"><span className="overline">Seven-day views</span><Pill>{g.channel}</Pill></div>
    <h2>{g.series}</h2>
    <div className="cluster">
      <b className="figure num">{g.recent.toLocaleString()}</b>
      <span className="muted">Median of the last three<br/>Previous three · {g.before.toLocaleString()}</span>
      {g.percentage !== null && <Pill>{g.percentage > 0 ? '+' : ''}{g.percentage}%</Pill>}
    </div>
    <div className="observations" role="group" aria-label="Views seven days after each service">
      {g.rows.map((r,i) => <button key={r.entry} type="button" aria-pressed={i === selected}
        aria-label={r.title + ', ' + r.views + ' views'} onClick={() => setSelected(i)}>
        <span className="bar-well"><b className="num">{r.views.toLocaleString()}</b><i style={{ height: 100 * r.views/max + 'px' }} /></span>
        <small>{new Intl.DateTimeFormat('en-US',{ month:'short', day:'numeric', timeZone: me.org.timezone }).format(new Date(r.at))}</small>
      </button>)}
    </div>
    <button className="row picked-reading" onClick={() => go('services', { entry: value.entry })}>
      <span className="row-main"><strong>{value.title}</strong><span className="muted">{dateShort(value.at, me.org.timezone)} · {value.views.toLocaleString()} views</span></span>
      <span className="faint">Receipt</span><Icon name="chevron" size={17} />
    </button>
    <details className="why-count"><summary>How the comparison works</summary>
      <p className="muted">Six public services from one schedule and channel, on the same weekday and hour. Each count came in seven days after the service, within twelve hours of that mark.</p>
      <p className="muted">The median is the middle value in each group of three. A person can watch more than once. These numbers alone cannot explain a change.</p>
    </details>
  </div>
}

function TryOne({ g, ideas, saved }: { g: Group; ideas: Idea[]; saved: () => void }) {
  const [i, setI] = useState(0)
  const [edit, setEdit] = useState(false)
  const [question, setQuestion] = useState(ideas[i].question)
  const [method, setMethod] = useState(ideas[i].method)
  const { run, busy } = useDo()
  const start = async () => {
    if (await run(() => call('POST', experiments, { observation: g.id, idea: i, question, method }), 'Experiment saved to Home')) saved()
  }
  return <div className="card stack idea">
    <div className="overline"><Icon name="spark" size={17} />One thing to try</div>
    <h2>{ideas[i].name}</h2>
    <p>{question}</p>
    <p className="muted">{method}</p>
    <div className="cluster">
      <button className="btn primary" onClick={() => setEdit(true)}>Plan a test</button>
      <button className="btn quiet" onClick={() => {
        const next = (i+1) % ideas.length
        setI(next); setQuestion(ideas[next].question); setMethod(ideas[next].method)
      }}>Another idea</button>
    </div>
    <span className="faint">Check understanding with your team. Views alone won’t tell you whether the wording helped.</span>
    {edit && <Sheet title="Plan a test" eyebrow={g.series} onClose={() => setEdit(false)}>
      <div className="stack">
        <Field label="Question to explore"><textarea className="textarea" value={question} rows={3} onChange={e => setQuestion(e.target.value)} maxLength={240} /></Field>
        <Field label="What will you try and how will you check it?"><textarea className="textarea" value={method} rows={5} onChange={e => setMethod(e.target.value)} maxLength={600} /></Field>
        <p className="muted">This reminder appears on the team’s Home screen. It won’t change a service or send a message.</p>
        <button className="btn primary" disabled={busy || question.trim().length < 5 || method.trim().length < 5} onClick={() => void start()}>Save experiment</button>
      </div>
    </Sheet>}
  </div>
}

function FollowUp({ t, saved }: { t: Trial; saved: () => void }) {
  const { go, me } = useStore()
  const [dialog, setDialog] = useState<'close' | 'voice' | null>(null)
  const [result, setResult] = useState<Result>('uncertain')
  const [note, setNote] = useState('')
  const [rule, setRule] = useState(t.suggested)
  const { run, busy } = useDo()
  const save = async () => {
    const voice = dialog === 'voice'
    const path = experiments + '/' + t.observation + (voice ? '/propose' : '/outcome')
    const payload = { version: t.version, ...(voice ? { rule } : { outcome: result, note }) }
    if (await run(() => call('POST', path, payload), voice ? 'Added to Brand voice draft' : 'Outcome recorded')) {
      setDialog(null); saved()
    }
  }
  return <div className="card stack">
    <div className="spread"><Pill tone={t.outcome === 'helpful' ? 'ok' : ''}>{t.outcome ? labels[t.outcome] : 'In progress'}</Pill><span className="faint">{t.owner}</span></div>
    <h3>{t.title}</h3>
    <span className="muted">{t.series} · {t.channel}{t.target && ' · ' + dateShort(t.target,me.org.timezone)}</span>
    <p>{t.question}</p>
    <p className="muted">{t.method}</p>
    {t.note && <div className="feedback">{t.note}</div>}
    {!t.outcome && <button className="btn primary" onClick={() => setDialog('close')}>Record outcome</button>}
    {t.outcome === 'helpful' && !t.proposed && <button className="btn" onClick={() => setDialog('voice')}>Propose a writing preference</button>}
    {t.proposed && <button className="btn" onClick={() => go('library', { studio: 'voice' })}>Review Brand voice · Revision {t.proposed}</button>}
    {dialog && <Sheet title={dialog === 'voice' ? 'Propose a writing preference' : 'What did you learn?'} onClose={() => setDialog(null)}>
      <div className="stack">
        {dialog === 'close' ? <>
          <Field label="Outcome"><select className="select" value={result} onChange={e => setResult(e.target.value as Result)}>{Object.entries(labels).map(([key,name]) => <option key={key} value={key}>{name}</option>)}</select></Field>
          <Field label="What did readers understand or miss?"><textarea className="textarea" rows={4} maxLength={600} value={note} onChange={e => setNote(e.target.value)} /></Field>
          <span className="muted">Describe the outcome without names or private details.</span>
        </> : <>
          <Field label="Style guidance for future writing"><textarea className="textarea" rows={4} maxLength={200} value={rule} onChange={e => setRule(e.target.value)} /></Field>
          <Notice>A person must approve the Brand voice draft before writing tools use this preference.</Notice>
        </>}
        <button className="btn primary" disabled={busy || (dialog === 'voice' ? rule.trim().length < 5 : !note.trim())} onClick={() => void save()}>{dialog === 'voice' ? 'Add to voice draft' : 'Save outcome'}</button>
      </div>
    </Sheet>}
  </div>
}

export function Learning() {
  const { me } = useStore()
  const { data, error, reload } = useLoad(() => call<Report>('GET', url))
  const [key, setKey] = useState('')
  if (error) return <Notice tone="warn">{error} <button className="btn sm" onClick={reload}>Try again</button></Notice>
  if (!data) return <Skeleton />
  const g = data.groups.find(x => x.id === key) ?? data.groups[0]
  const active = data.experiments.find(t => !t.outcome)
  const past = data.experiments.filter(t => t.outcome)
  const used = g && past.find(t => t.observation === g.id)
  return <>
    {window.__URPOST_DEMO__ && <Pill>Fictional service history · Demo only</Pill>}
    {data.groups.length > 1 && <Field label="Schedule and channel"><select className="select" value={g.id} onChange={e => setKey(e.target.value)}>
      {data.groups.map(group => <option key={group.id} value={group.id}>{group.series} · {group.channel}</option>)}</select></Field>}
    <div className={can(me,'brand.write') && (g || active) ? 'studio-columns' : 'stack'}>
      {g ? <Comparison group={g} key={g.id} /> : <div className="card stack-s">
        <div className="spread"><strong>Seven-day views</strong><Pill>{data.count} of 6</Pill></div>
        <p className="muted">We’ll compare views once six public services in one schedule have seven-day readings on the same channel, weekday and hour within fourteen weeks.</p>
      </div>}
      {active || used ? <FollowUp t={(active ?? used)!} saved={reload} /> : g && can(me,'brand.write') && <TryOne key={g.id} g={g} ideas={data.ideas} saved={reload} />}
    </div>
    {data.post_times && <Section title="When your posts reach people">
      <div className="card stack">
        <strong>{data.post_times.measured} seven-day readings · {me.org.timezone}</strong>
        <p className="muted">Public Weekly Studio posts on Facebook, Instagram and YouTube. We compare reactions or likes plus comments on the same channel and format over 14 weeks. Each hour needs three different dates. Missing counts are excluded.</p>
        {data.post_times.missing > 0 && <span>{data.post_times.missing} unavailable readings</span>}
        {!data.post_times.rows.length && <Notice>No clear lead between two comparable hours yet. Weekly Studio will keep your usual schedule suggestions.</Notice>}
        {data.post_times.rows.map(r => <div className="stack-s" key={r.channel + r.kind}>
          <strong>{r.name} · {r.kind} · Try {r.best.hour}:00</strong>
          <span>Median interactions at {r.best.hour}:00 were {r.best.median} across {r.best.days} dates, compared with {r.next.median} at {r.next.hour}:00 across {r.next.days} dates.</span>
        </div>)}
        <small>Timing is one possible explanation. Try a suggested time in Review &amp; schedule and compare results.</small>
      </div>
    </Section>}
    {past.some(t => t !== used || active) && <Section title="Earlier experiments"><div className="week-grid">{past.filter(t => t !== used || active).map(t => <FollowUp key={t.observation} t={t} saved={reload} />)}</div></Section>}
  </>
}
