import { useEffect, useRef, useState } from 'react'
import { call, can } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Icon, isoToZoned, Notice, PageHead, Pill, Section, Sheet, Skeleton, Tabs, timeOf, useDo, useLoad, useToast, zonedToIso, type IconName } from '../ui'
import { ReviewSheet } from '../screens/Review'
import { AssignmentButton } from './Team'

type Moment = { first: number; last: number; question: number }
type Cue = { start: number; end: number; text: string }
type Usage = { voice: number | null; model: string; provider: string; cost: number }
type Item = {
  id: number; rev: number; kind: string; title: string; media_id: number | null; stale: boolean; approved: boolean
  at: string; channels: number[]; eligible: number[]; entry: number | null; status: string | null
  job: { id: number; status: string; progress: number; error: string | null } | null
  proof: (Moment & { start: number; end: number; method: string; model?: string; voice?: number }) | null
}
type Studio = {
  title: string; source: { rev: number; fingerprint: string; recording_id: number; video_id: number; omitted: number; truncated: boolean }
  lines: Cue[]; voice: number | null; formats: Record<string, string>; questions: string[]; configured: boolean; can_render: boolean
  references: { name: string; valid: boolean; verse: string }[]; kjv: boolean; dismissed: number[]
  model: string; estimate: number; remaining: number; suggestion: { moments: Moment[]; usage: Usage } | null; items: Item[]
}
const clock = (t: number) => Math.floor(t/60) + ':' + String(Math.floor(t%60)).padStart(2,'0')
const icons: Record<string, IconName> = { quote: 'image', clip: 'video', highlight: 'play', article: 'content', study: 'file', devotional: 'sun', social: 'channels', newsletter: 'mail', thumbnail: 'studio' }
const money = (v: number) => '$' + v.toFixed(4)
const apiPath = (id: number) => '/api/creative/' + id
const waiting = (item: Item) => item.job && ['queued', 'leased'].includes(item.job.status)
const canPlan = (x: Item) => !x.stale && !x.entry && x.approved && x.eligible.length > 0
const pin = (d: Studio) => ({ rev: d.source.rev, fingerprint: d.source.fingerprint })
const media = (id: number) => '/api/library/' + id + '/file?inline=true'

export function WeekScreen() {
  const { content, entries, open, go, ready } = useStore()
  const services = content.filter(c => c.kind === 'broadcast' && !c.archived_at && c.media_id)
  const service = services.find(c => c.id === open?.content)
  if (!ready) return <Skeleton />
  return <>
    <button className="back" onClick={() => go(service ? 'week' : 'create')}><Icon name="chevron" size={16} />{service ? 'Choose a service' : 'Create'}</button>
    {service ? <StudioPanel key={service.id + '-' + open?.rev} id={service.id} title={service.title} rev={open?.rev ?? service.latest_rev} /> : <>
      <PageHead eyebrow="Create" title="Weekly studio" lede="Choose the recording you want to work from. Each draft keeps a link to its source." />
      <Section title="Service recordings">
        {services.length ? <div className="list">{services.map(c => {
          const e = entries.find(e => e.content_id === c.id && e.live && e.status === 'published')
          const rev = e?.rev ?? c.latest_rev
          return <button key={c.id} className="row" onClick={() => go('week', { content: c.id, rev })}>
            <span className="tile-icon"><Icon name="video" /></span>
            <span className="row-main"><span className="row-title">{c.revisions.find(r => r.rev === rev)?.title || c.title}</span>
              <span className="muted">{e ? 'Aired' : 'Latest'} · Revision {rev}</span></span><Icon name="chevron" /></button>
        })}</div> : <Empty title="Add a recording" icon="video">Start from an uploaded service video with a timed transcript.</Empty>}
      </Section>
      <div><button className="btn" onClick={() => go('library', { studio: 'files' })}>Open recording library</button></div>
    </>}
  </>
}

function StudioPanel({ id, rev, title }: { id: number; rev: number; title: string }) {
  const { go, me, refresh } = useStore()
  const { data, error, reload } = useLoad(() => call<Studio>('GET', apiPath(id) + '?rev=' + rev))
  const [tab, setTab] = useState<'moments' | 'work'>('moments')
  useEffect(() => { document.getElementById('main')?.scrollTo({ top: 0 }) }, [id, tab])
  const inProgress = data?.items.some(waiting)
  useEffect(() => {
    if (!inProgress) return
    const timer = setInterval(() => { if (!document.hidden) { void reload(); void refresh() } }, 5000)
    return () => clearInterval(timer)
  }, [reload, refresh, inProgress])
  if (error) return <>
    <PageHead eyebrow="Weekly studio" title={title} />
    <Notice tone="warn">{error}</Notice>
    <div className="cluster"><button className="btn" onClick={() => go('service', { content: id, svc: 'after' })}>Check transcript</button>
      <button className="btn" onClick={() => go('library', { studio: 'files' })}>Recording library</button><button className="btn" onClick={reload}>Try again</button></div>
  </>
  if (!data) return <Skeleton />
  return <>
    <PageHead eyebrow={'Weekly studio · Revision ' + data.source.rev} title={data.title}>
      {can(me,'content.approve') && <button className="btn" onClick={() => go('teaching', { content: id, rev })}>Teaching archive</button>}
      <button className="btn" onClick={() => go('service', { content: id, svc: 'after' })}>View service<Icon name="arrow" size={17} /></button>
    </PageHead>
    <Tabs label="Weekly studio" tabs={[{ id: 'moments', label: 'Source & drafts' }, { id: 'work', label: 'Review & schedule (' + data.items.length + ')' }]} value={tab} onChange={setTab} />
    {tab === 'moments' ? <Moments key={data.source.fingerprint} d={data} id={id} reload={reload} review={() => setTab('work')} /> :
      <WeekPlan d={data} id={id} reload={reload} create={() => setTab('moments')} />}
    {!data.can_render && can(me, 'jobs.create') && <p className="faint">Video rendering requires the Clips add-on. Graphics and writing are available independently.</p>}
  </>
}

function Moments({ d, id, reload, review }: { d: Studio; id: number; reload: () => Promise<void>; review: () => void }) {
  const { me, go, refresh } = useStore()
  const [picked, pick] = useState<Moment>(() => d.suggestion?.moments.find(m => !d.dismissed.includes(m.first)) ?? { first: 0, last: Math.min(1, d.lines.length-1), question: 0 })
  const [chosen, setChosen] = useState(['quote','social'])
  const [issue, setIssue] = useState('')
  const [reason, setReason] = useState('')
  const [query, setQuery] = useState('')
  const [dismiss, setDismiss] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const start = useRef(Date.now())
  const player = useRef<HTMLVideoElement>(null)
  const { busy, run } = useDo()
  const toast = useToast()
  const { first, last, question } = picked
  const line = d.lines[first], end = d.lines[last].end
  const matching = d.suggestion?.moments.some(m => m.first === first && m.last === last && m.question === question)
  const canRun = can(me, 'jobs.create')
  const select = (m: Moment) => {
    pick(m)
    setDismiss(false); setReason(''); start.current = Date.now()
    if (player.current) { player.current.pause(); player.current.currentTime = d.lines[m.first].start }
  }
  const find = async () => {
    const r = await run(() => call<NonNullable<Studio['suggestion']>>('POST', apiPath(id) + '/suggest', pin(d)))
    if (r) { await reload(); select(r.moments[0]) }
  }
  const skip = async () => {
    if (await run(() => call<{ok: boolean}>('POST', apiPath(id) + '/dismiss', { ...pin(d), first, reason, elapsed: Math.floor((Date.now()-start.current)/1000) }), 'Feedback recorded')) {
      setDismiss(false); setReason(''); await reload()
      const next = d.suggestion?.moments.find(m => m.first !== first && !d.dismissed.includes(m.first))
      if (next) select(next)
    }
  }
  const save = async () => {
    setSubmitting(true); setIssue('')
    const fails: string[] = []
    let success = 0
    try {
      for (const kind of chosen) {
        try {
          const r = await call<{ content_id: number; reused: boolean }>('POST', apiPath(id) + '/draft',
            { ...pin(d), kind, ...picked, from_suggestion: !!matching })
          success++
          if (canRun && d.can_render && !r.reused && ['clip','highlight'].includes(kind)) await call('POST', '/api/creative/items/' + r.content_id + '/render')
        } catch (e) { fails.push(d.formats[kind] + ' · ' + (e instanceof Error ? e.message : 'Could not save')) }
      }
      await Promise.all([refresh(), reload()])
      if (success) toast(success + (success === 1 ? ' draft ready for review' : ' drafts saved or reused'))
      if (fails.length) setIssue(fails.join(' · '))
      else review()
    } finally { setSubmitting(false) }
  }
  const results = d.lines.map((s,i) => ({ ...s, i })).filter(s => s.text.toLowerCase().includes(query.trim().toLowerCase()))
  return <>
    <div className="studio-columns">
      <div className="stack">
        <section className="card stack">
          <div className="spread"><strong>Source recording</strong><Pill>{clock(line.start)} – {clock(end)}</Pill></div>
          <video className="studio-player" key={first + '-' + last} controls playsInline preload="metadata" ref={player} src={media(d.source.video_id) + '#t=' + line.start + ',' + end}
            onTimeUpdate={e => { if (e.currentTarget.currentTime >= end) e.currentTarget.pause() }} />
          <blockquote className="exact-quote">“{line.text}”</blockquote>
          <p className="faint">Exact transcript · {d.lines.length} lines · {d.source.omitted} excluded{d.source.truncated ? ' · Partial transcript' : ''}</p>
          <button className="btn sm studio-jump" onClick={() => document.getElementById('studio-suggestions')?.scrollIntoView({ block: 'start' })}><Icon name="spark" size={16} />Suggestions & formats</button>
          <details className="workspace-fold"><summary>Choose another passage</summary>
            <input type="search" className="input" aria-label="Search transcript" placeholder="Search this recording" value={query} onChange={e => setQuery(e.target.value)} />
            <div className="cue-list">{results.slice(0,100).map(s => <button key={s.i} aria-pressed={first === s.i} onClick={() => select({ first: s.i, last: s.i, question })}>
              <b>{clock(s.start)}</b>{s.text}</button>)}
              {results.length > 100 && <p className="faint">Showing the first 100 matches. Narrow your search.</p>}
              {!results.length && <p>No matches.</p>}
            </div>
          </details>
          <Field label="End of passage"><select className="select" value={last} onChange={e => pick({ ...picked, last: Number(e.target.value) })}>
            {d.lines.slice(first,first+25).map((s,i) => <option key={i} value={first+i}>{clock(s.end)} · {s.text.slice(0,50)}</option>)}
          </select></Field>
          <details className="workspace-fold"><summary>Scripture check · {d.references.length} reference{d.references.length === 1 ? '' : 's'}</summary>
            <p className="muted">This check covers the full permitted transcript. Compare the speaker’s words against the cited passage. Reference lookup cannot establish intent or translation.</p>
            {!d.kjv ? <Notice tone="warn">The local KJV edition is unavailable. Verify against the intended translation.</Notice>
              : d.references.length === 0 ? <span className="faint">No recognized chapter or verse references. Check names manually.</span>
              : d.references.map((ref,i) => <div key={i} className="stack-s"><strong>{ref.name}</strong><span>{!ref.valid ? 'Reference needs checking' : ref.verse ? 'KJV · ' + ref.verse : 'Chapter found in the KJV. No verse specified.'}</span></div>)}
          </details>
        </section>
      </div>
      <div className="stack">
        <section className="card stack-s" id="studio-suggestions">
          <div className="spread"><strong className="cluster"><Icon name="spark" size={19} />Suggested moments</strong><Pill>{d.voice ? 'Voice v' + d.voice : 'No approved voice'}</Pill></div>
          {d.suggestion ? <>
            {d.suggestion.moments.filter(m => !d.dismissed.includes(m.first)).map(m =>
              <button key={m.first} className="moment" aria-pressed={first === m.first} onClick={() => select(m)}>
                <b>{clock(d.lines[m.first].start)}</b><span>{d.lines[m.first].text}</span></button>)}
            <p className="faint">{window.__URPOST_DEMO__ ? 'Simulated suggestions' : d.suggestion.usage.model} · {money(d.suggestion.usage.cost)} estimated · Reusable</p>
            {matching && !d.dismissed.includes(first) && (dismiss ? <div className="stack-s">
              <Field label="Why skip this moment?"><input className="input" value={reason} maxLength={500} onChange={e => setReason(e.target.value)} /></Field>
              <button className="btn sm" disabled={!reason.trim() || busy} onClick={() => void skip()}>Save feedback</button>
            </div> : <button className="link-btn" onClick={() => setDismiss(true)}>Skip this moment</button>)}
          </> : !d.configured || !canRun ? <p className="muted">Select lines on the recording to work by hand.{!d.configured && can(me, 'library.settings') && <> <button className="link-btn" onClick={() => go('ai')}>Connect a writing provider</button></>}</p> : <>
            <p className="muted">Ask AI to select moments from permitted lines. The original words stay intact.</p>
            <p className="faint">{window.__URPOST_DEMO__ ? 'Demo · No charge' : d.model} · Up to {money(d.estimate)} of {money(d.remaining)} remaining</p>
            <button className="btn" disabled={busy || d.estimate > d.remaining} onClick={() => void find()}>{busy ? 'Finding moments…' : d.estimate > d.remaining ? 'Writing limit reached' : 'Find moments'}</button>
          </>}
        </section>
        <section className="card stack">
          <strong>What would you like to make?</strong>
          <div className="format-grid">{Object.entries(d.formats).map(([key,label]) => <button className="format" key={key} aria-pressed={chosen.includes(key)}
            disabled={submitting} onClick={() => setChosen(chosen.includes(key) ? chosen.filter(k => k !== key) : [...chosen,key])}>
            <Icon name={icons[key]} size={18} /><span>{label}</span>{chosen.includes(key) && <Icon name="check" size={16} />}</button>)}</div>
          <Field label="Reflection prompt"><select className="select" value={question} onChange={e => pick({ ...picked, question: Number(e.target.value) })}>
            {d.questions.map((q,i) => <option key={i} value={i}>{q}</option>)}
          </select></Field>
          <p className="faint">Quotes use the first line. Longer pieces use the selected passage. Each item needs its own approval.</p>
          {issue && <Notice tone="warn">{issue}</Notice>}
          <button className="btn primary" disabled={!chosen.length || submitting || busy} onClick={() => void save()}>{submitting ? 'Preparing…' : 'Prepare ' + chosen.length + (chosen.length === 1 ? ' draft' : ' drafts')}</button>
        </section>
      </div>
    </div>
  </>
}

type Pick = { id: number; rev: number; at: string; channels: number[] }

function WeekPlan({ d, id, reload, create }: { d: Studio; id: number; reload: () => Promise<void>; create: () => void }) {
  const { me, channels, content, refresh, go } = useStore()
  const [reviewing, setReviewing] = useState<number | null>(null)
  const [selected, setSelected] = useState<Pick[]>([])
  const [confirm, setConfirm] = useState(false)
  const { run, busy } = useDo()
  const tz = me.org.timezone
  // A teammate can create drafts while this tab is already open. Refresh both
  // the list used by the review sheet and the exact revisions in the studio.
  useEffect(() => {
    const sync = () => { if (!document.hidden) void Promise.all([refresh(), reload()]) }
    sync()
    document.addEventListener('visibilitychange', sync)
    return () => document.removeEventListener('visibilitychange', sync)
  }, [refresh, reload])
  const isScheduler = can(me,'schedule.edit')
  const canReview = can(me,'content.approve')
  const current = (v: Pick) => d.items.some(x => x.id === v.id && x.rev === v.rev && canPlan(x))
  const invalid = selected.some(v => !current(v) || !v.channels.length || !v.at || +new Date(v.at) <= Date.now())
  function update(key: number, patch: Partial<Pick>) { setSelected(selected.map(v => v.id === key ? { ...v, ...patch } : v)) }
  async function schedule() {
    const done = await run(() => call<{ entries: number[] }>('POST', apiPath(id) + '/schedule', { ...pin(d), selected }), 'Selected posts scheduled')
    if (done) { setSelected([]); setConfirm(false) }
    await Promise.all([refresh(),reload()])
  }
  const render = async (x: Item) => {
    await run(() => waiting(x) ? call('POST','/api/jobs/' + x.job!.id + '/cancel') : call('POST','/api/creative/items/' + x.id + '/render'))
    await reload()
  }
  if (!d.items.length) return <Empty icon="compose" title="No drafts yet" action={<button className="btn primary" onClick={create}>Select a passage</button>}>Start with a moment from this recording.</Empty>
  return <>
    <div className="metric-grid">{[
      [d.items.length,'Created'], [d.items.filter(i => !i.approved && !i.stale).length,'Need review'],
      [d.items.filter(canPlan).length,'Ready to schedule'], [d.items.filter(i => i.status === 'scheduled').length,'Scheduled']
    ].map(([v,label]) => <div key={label}><b>{v}</b><span className="muted">{label}</span></div>)}</div>
    {selected.length > 0 && <div className="cluster">
      <button className="btn primary" disabled={busy || invalid} onClick={() => setConfirm(true)}>Review schedule ({selected.length})</button>
      <button className="btn" onClick={() => setSelected([])}>Clear selection</button>
      {invalid && <p className="muted">Check each selected revision, time and channel.</p>}
    </div>}
    <div className="week-grid">{d.items.map(x => {
      const post = content.find(c => c.id === x.id && c.latest_rev === x.rev)
      const v = selected.find(s => s.id === x.id)
      const clip = ['clip','highlight'].includes(x.kind)
      const incomplete = clip && !x.media_id
      return <section className="card stack" key={x.id}>
        <div className="spread">
          <strong className="cluster"><Icon name={icons[x.kind]} size={20} />{d.formats[x.kind]}</strong>
          <Pill tone={x.stale ? 'bad' : x.approved ? 'ok' : 'warn'}>{x.stale ? 'Check source' : x.status || (incomplete ? waiting(x) ? 'Rendering' : 'Needs video' : x.approved ? 'Approved' : 'Draft')}</Pill>
        </div>
        {x.media_id && (clip ? <video className="week-art" controls playsInline src={media(x.media_id)} preload="metadata" /> : <img className="week-art" loading="lazy" src={media(x.media_id)} alt={d.formats[x.kind]} />)}
        {post && <p className="week-text">{post.revisions.at(-1)?.body}</p>}
        <span className="faint">Revision {x.rev}{x.proof && <> · {clock(x.proof.start)}–{clock(x.proof.end)} · {x.proof.method}{x.proof.voice ? ' · Voice v' + x.proof.voice : ''}</>}</span>
        {x.proof && <details className="workspace-fold"><summary>Check the source</summary>
          <video controls playsInline className="studio-player" preload="none" src={media(d.source.video_id) + '#t=' + x.proof.start + ',' + x.proof.end} />
          {d.lines.slice(x.proof.first,x.proof.last+1).map(s => <p className="muted" key={s.start}>{clock(s.start)} · {s.text}</p>)}
          <p className="faint">Compare any edits, titles and reflection questions against the original speech.</p>
        </details>}
        {x.job?.error && <Notice tone="warn">{x.job.error}</Notice>}
        <div className="cluster">
          {x.entry && <button className="btn sm" onClick={() => go('calendar', { entry: x.entry! })}>{x.status === 'scheduled' ? 'Preview & manage' : 'View post details'}</button>}
          {incomplete && !x.stale && can(me,'jobs.create') && d.can_render && <button className="btn sm" disabled={busy} onClick={() => void render(x)}>{waiting(x) ? 'Cancel render' : x.job ? 'Resume render' : 'Make video'}</button>}
          {post && !x.stale && !x.approved && canReview && !incomplete && <button className="btn sm primary" onClick={() => setReviewing(x.id)}>Review revision {x.rev}</button>}
          <button className="btn sm" onClick={() => go('content', { content: x.id })}>Open post</button>
          {x.approved && !x.stale && x.kind === 'newsletter' && <a className="btn sm primary" download href={'/api/teaching/letters/' + x.id + '/' + x.rev + '.eml'}>Download email draft</a>}
          {x.approved && !x.stale && x.kind === 'article' && isScheduler && <button className="btn sm" onClick={() => go('services', {schedule: x.id})}>Website options</button>}
          {post && !x.approved && <AssignmentButton compact target={{ content: post }} />}
        </div>
        {x.approved && !x.stale && !x.entry && !x.eligible.length && <span className="muted">No connected channel can accept this format. Check channels or use an export.</span>}
        {!x.entry && !x.stale && !v && <span className="muted">Suggested · {dateShort(x.at,tz)} at {timeOf(x.at,tz)} ({tz}) · Not scheduled</span>}
        {isScheduler && canPlan(x) && <>
          <label className="check"><input type="checkbox" checked={!!v} onChange={() => setSelected(v ? selected.filter(s => s.id !== x.id) : [...selected, { id: x.id, rev: x.rev, at: x.at, channels: x.channels }])} />Include in schedule</label>
          {v && <div className="stack-s">
            <Field label={'Time in ' + tz}><input className="input" type="datetime-local" value={v.at ? isoToZoned(v.at, tz) : ''} onChange={e => update(x.id, { at: e.target.value ? zonedToIso(e.target.value,tz) : '' })} /></Field>
            {channels.filter(c => x.eligible.includes(c.id)).map(c => <label className="check" key={c.id}><input type="checkbox" checked={v.channels.includes(c.id)} onChange={() => update(x.id, { channels: v.channels.includes(c.id) ? v.channels.filter(n => n !== c.id) : [...v.channels,c.id] })} />{c.name}</label>)}
          </div>}
        </>}
      </section>
    })}</div>
    {selected.length > 0 && <button className="btn primary" disabled={busy || invalid} onClick={() => setConfirm(true)}>Review selected dates</button>}
    {reviewing && <ReviewSheet startId={reviewing} single onClose={() => { setReviewing(null); void reload() }} />}
    {confirm && <Sheet title="Confirm dates and channels" eyebrow={tz} onClose={() => setConfirm(false)}>
      <Notice tone="warn">These approved posts will go to the selected channels at the times below. YouTube video visibility is public. WordPress receives a draft.</Notice>
      {selected.map(v => <section className="stack-s" key={v.id}>
        <strong>{d.items.find(x => x.id === v.id)?.title} · Revision {v.rev}</strong>
        <span>{dateShort(v.at,tz)} · {timeOf(v.at,tz)}</span><span>{channels.filter(c => v.channels.includes(c.id)).map(c => c.name).join(', ')}</span>
      </section>)}
      <button className="btn primary" disabled={busy || invalid} onClick={() => void schedule()}>Schedule {selected.length} approved {selected.length === 1 ? 'post' : 'posts'}</button>
    </Sheet>}
  </>
}
