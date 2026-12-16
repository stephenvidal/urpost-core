import type { Timing } from './Learning'
import { Remember } from '../screens/Remember'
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
  alternatives?: (Timing & { at: string })[]
  id: number; rev: number; kind: string; title: string; media_id: number | null; stale: boolean; approved: boolean
  at: string; channels: number[]; eligible: number[]; entry: number | null; status: string | null
  job: { id: number; status: string; progress: number; error: string | null } | null
  proof: (Moment & { start: number; end: number; method: string; model?: string; voice?: number }) | null
}
type Studio = {
  programs?: Record<string, Proposal[]>; default_mix?: string
  title: string; source: { first: number; last: number; range_version: number; rev: number; fingerprint: string; recording_id: number; video_id: number; omitted: number; truncated: boolean }
  lines: Cue[]; voice: number | null; formats: Record<string, string>; questions: string[]; configured: boolean; can_render: boolean
  references: { name: string; valid: boolean; verse: string }[]; kjv: boolean; dismissed: number[]
  model: string; estimate: number; remaining: number; suggestion: { range?: number[]; moments: Moment[]; usage: Usage } | null; items: Item[]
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
    {tab === 'moments' ? <Moments key={data.source.fingerprint + ':' + data.source.range_version} d={data} id={id} reload={reload} review={() => setTab('work')} /> :
      <WeekPlan d={data} id={id} reload={reload} create={() => setTab('moments')} />}
    {!data.can_render && can(me, 'jobs.create') && <p className="faint">Video rendering requires the Clips add-on. Graphics and writing are available independently.</p>}
  </>
}

function sentences(d: Studio) {
  const groups: Moment[] = []
  let start = d.source.first
  for (let i=start; i<=d.source.last; i++) {
    const row = d.lines[i]
    if (i === d.source.last || /[.!?][”"’]*$/.test(row.text.trim()) || i-start >= 7 || d.lines[i+1].start-row.end > 2) {
      groups.push({ first:start, last:i, question:0 })
      start = i+1
    }
  }
  return groups
}

function Wording({id,d,moment,accept}: {id:number; d:Studio; moment:Moment; accept:(mode:string,text:string)=>void}) {
  const [mode, setMode] = useState('paraphrase')
  const [instruction, direct] = useState('')
  const [options, show] = useState<string[]>([])
  const [text, edit] = useState('')
  const [attempt, retry] = useState(0)
  const {busy,run} = useDo()
  return <div className="stack-s">
    <div className="cluster">{['paraphrase','reflection'].map(m => <button key={m} className={'btn sm'+(mode===m?' primary':'')} disabled={busy}
      onClick={() => {setMode(m);show([]);edit('');retry(0)}}>{m==='paraphrase'?'Polished paraphrase':'Reflection'}</button>)}</div>
    <Field label="Direction (optional)"><input className="input" value={instruction} maxLength={500} onChange={e=>direct(e.target.value)} placeholder="Shorter, devotional, or closer to Pastor’s tone" /></Field>
    <button className="btn" disabled={busy} onClick={async()=>{
      const result = await run(()=>call<{options:string[]}>('POST',apiPath(id)+'/rewrite',{...pin(d), ...moment,mode,instruction,attempt}))
      if(result){show(result.options);edit(result.options[0]);retry(attempt+1)}
    }}><Icon name="spark" size={16}/>{busy?'Writing…':attempt?'Try again':'Suggest wording'}</button>
    <Remember field="writing_direction" value={instruction} />
    {options.map((o,i)=><button className="moment" key={i} aria-pressed={text===o} onClick={()=>edit(o)}>{o}</button>)}
    <Field label="Edit before accepting"><textarea className="textarea" rows={3} maxLength={1500} value={text} onChange={e=>edit(e.target.value)} /></Field>
    <div className="cluster"><button className="btn primary" disabled={!text.trim()||busy} onClick={()=>accept(mode,text.trim())}>Accept {mode}</button>
      <button className="btn" onClick={()=>{show([]);edit('');accept('exact','')}}>Decline · use original</button></div>
    <small>Rewrites are labeled separately from direct quotes. Audio and captions stay original.</small>
  </div>
}

type Proposal = { kind: string; moment: Moment }
const mixes: Record<string, string> = { balanced: 'Balanced week', teaching: 'Deeper study', outreach: 'Outreach' }
const videoKind = (k: string) => k === 'clip' || k === 'highlight'

function PrepareWeek({ d, id, reload, review }: { d: Studio; id: number; reload: () => Promise<void>; review: () => void }) {
  const { me, refresh } = useStore()
  const toast = useToast()
  const [mix, setMix] = useState(d.default_mix ?? 'balanced')
  const [custom, setCustom] = useState<Proposal[] | null>(null)
  const [render, setRender] = useState(false)
  const [progress, setProgress] = useState('')
  const [issue, setIssue] = useState('')
  const moments = d.suggestion!.moments.filter(m => !d.dismissed.includes(m.first))
  const rows = custom ?? d.programs?.[mix] ?? []
  const choices = (kind: string, except = -1) => moments.filter(m => {
    const duration = d.lines[m.last].end - d.lines[m.first].start
    return (!videoKind(kind) || duration >= 5 && duration <= 180)
      && !d.items.some(x => x.kind === kind && x.proof?.first === m.first)
      && !rows.some((x, i) => i !== except && x.kind === kind && x.moment.first === m.first)
  })
  const valid = rows.every((r, i) => choices(r.kind, i).some(m => m.first === r.moment.first))
  const words = (m: Moment) => d.lines.slice(m.first, m.last + 1).map(l => l.text).join(' ')
  async function create() {
    setIssue('')
    const retry: Proposal[] = [], errors: string[] = []
    try {
      for (const row of rows) {
        setProgress('Preparing ' + (rows.indexOf(row) + 1) + ' of ' + rows.length)
        let saved = false
        try {
          const r = await call<{ content_id: number; reused: boolean }>('POST', apiPath(id) + '/draft',
            { ...pin(d), kind: row.kind, ...row.moment, from_suggestion: true })
          saved = true
          if (!r.reused && render && videoKind(row.kind)) await call('POST', '/api/creative/items/' + r.content_id + '/render')
        } catch (e) {
          if (!saved) retry.push(row)
          errors.push(d.formats[row.kind] + (saved ? ' saved. Retry rendering in Review. ' : ' · ') + (e as Error).message)
        }
      }
      setCustom(retry)
      await Promise.all([refresh(), reload()])
      if (errors.length) setIssue(errors.join(' · '))
      else { toast('Drafts ready for review'); review() }
    } finally { setProgress('') }
  }
  return <details id="prepare-week" className="workspace-fold"><summary>Prepare my week · {rows.length} drafts</summary>
    <div className="stack" inert={!!progress}>
      <p className="muted">Start with suggested moments. Swap a passage or change the mix. Each draft needs approval before scheduling.</p>
      <div className="cluster">{Object.entries(mixes).map(([key, label]) =>
        <button className={'btn sm' + (mix === key ? ' primary' : '')} aria-pressed={mix === key} key={key}
          onClick={() => { setMix(key); setCustom(null) }}>{label}</button>)}</div>
      {!valid && <Notice tone="warn">Some selections changed. Choose a mix again to refresh.</Notice>}
      {rows.map(({ kind, moment }, i) => <div key={i} className="stack-s">
        <div className="spread"><strong>{i + 1} · {d.formats[kind]}</strong>
          <button className="link-btn" onClick={() => setCustom(rows.filter((_, n) => n !== i))}>Remove</button></div>
        <select aria-label={'Passage for ' + d.formats[kind]} className="select" value={moment.first}
          onChange={e => setCustom(rows.map((r, n) => i === n ? { kind, moment: moments.find(m => m.first === +e.target.value)! } : r))}>
          {choices(kind, i).map(m => <option key={m.first} value={m.first}>{clock(d.lines[m.first].start)} · {words(m).slice(0, 65)}</option>)}
        </select>
        <span>{words(moment)}</span>
      </div>)}
      <div className="cluster">{Object.entries(d.formats).map(([kind, label]) => {
        const next = choices(kind)[0]
        if (videoKind(kind) && !d.can_render) return null
        return <button key={kind} className="btn sm" disabled={!next || rows.length >= 12}
          onClick={() => setCustom([...rows, { kind, moment: next }])}>+ {label}</button>
      })}</div>
      {!rows.length && <small>Choose available formats above or select another passage below.</small>}
      {rows.some(r => videoKind(r.kind)) && can(me, 'jobs.create') && <label>
        <input type="checkbox" checked={render} onChange={e => setRender(e.target.checked)} /> Queue new videos for rendering</label>}
      <button className="btn primary" disabled={!!progress || !rows.length || !valid} onClick={create}>Create {rows.length} drafts for review</button>
    </div>
    <div role="status">{progress}</div>
    {issue && <Notice tone="warn">{issue}</Notice>}
  </details>
}

function Moments({ d, id, reload, review }: { d: Studio; id: number; reload: () => Promise<void>; review: () => void }) {
  const { me, go, refresh } = useStore()
  const groups = sentences(d)
  const [lo, setLo] = useState(Math.min(d.source.first,d.lines.length-1))
  const [hi, setHi] = useState(Math.max(0,d.source.last))
  const [copy,setCopy] = useState({mode:'exact',wording:''})
  const words = (m:Moment) => d.lines.slice(m.first,m.last+1).map(l=>l.text).join(' ')
  const [picked, pick] = useState<Moment>(() => d.suggestion?.moments.find(m => !d.dismissed.includes(m.first)) ?? groups[0] ?? {first:0,last:0,question:0})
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
    pick(m);setCopy({mode:"exact",wording:""})
    setDismiss(false); setReason(''); start.current = Date.now()
    if (player.current) { player.current.pause(); player.current.currentTime = d.lines[m.first].start }
  }
  const find = async () => {
    const r = await run(() => call<NonNullable<Studio['suggestion']>>('POST', apiPath(id) + '/suggest', pin(d)))
    if (r) { await reload(); select(r.moments[0]); requestAnimationFrame(() => { const panel = document.querySelector<HTMLDetailsElement>("#prepare-week"); if (panel) { panel.open = true; panel.scrollIntoView({ block: "nearest" }) } }) }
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
            { ...pin(d), kind, ...picked, ...(kind==='thumbnail'?{}:copy), from_suggestion: !!matching })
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
  const results = groups.filter(s => words(s).toLowerCase().includes(query.trim().toLowerCase()))
  return <>
    <details className="workspace-fold"><summary>Teaching boundaries · {groups.length ? clock(d.lines[d.source.first].start)+' – '+clock(d.lines[d.source.last].end) : 'Adjust the excluded range'}</summary>
      <div className="stack-s">
        <small>Leave out lyrics and the closing invitation. This changes the shared Studio selection only. Protected sections stay hidden.</small>
        <Field label="Begin teaching"><select className="select" value={lo} onChange={e=>setLo(+e.target.value)}>{d.lines.map((l,i)=><option key={i} value={i}>{clock(l.start)} · {l.text.slice(0,55)}</option>)}</select></Field>
        <Field label="End teaching"><select className="select" value={hi} onChange={e=>setHi(+e.target.value)}>{d.lines.map((l,i)=><option key={i} value={i}>{clock(l.end)} · {l.text.slice(0,55)}</option>)}</select></Field>
        {d.suggestion?.range && <button className="btn" onClick={()=>{setLo(d.suggestion!.range![0]);setHi(d.suggestion!.range![1])}}>Preview AI boundaries</button>}
        <button className="btn" disabled={busy||hi<lo} onClick={()=>void run(async()=>{await call('PUT',apiPath(id)+'/teaching',{...pin(d),first:lo,last:hi,version:d.source.range_version});await reload()},'Teaching boundaries saved')}>Save boundaries</button>
      </div>
    </details>
    {d.suggestion && d.programs ? <PrepareWeek d={d} id={id} reload={reload} review={review} /> :
      !!groups.length && d.configured && canRun && !d.suggestion && <div className="cluster">
        <button className="btn primary" disabled={busy || d.estimate > d.remaining} onClick={() => void find()}>{busy ? 'Finding moments…' : 'Prepare my week'}</button>
        <small>Find moments first · up to {money(d.estimate)} · preview before creating drafts</small>
      </div>}
    {!!groups.length && <div className="studio-columns">
      <div className="stack">
        <section className="card stack">
          <div className="spread"><strong>Source recording</strong><Pill>{clock(line.start)} – {clock(end)}</Pill></div>
          <video className="studio-player" key={first + '-' + last} controls playsInline preload="metadata" ref={player} src={media(d.source.video_id) + '#t=' + line.start + ',' + end}
            onTimeUpdate={e => { if (e.currentTarget.currentTime >= end) e.currentTarget.pause() }} />
          <blockquote className="exact-quote">“{words(picked)}”</blockquote>
          <p className="faint">Exact transcript · {d.lines.length} lines · {d.source.omitted} excluded{d.source.truncated ? ' · Partial transcript' : ''}</p>
          <button className="btn sm studio-jump" onClick={() => document.getElementById('studio-suggestions')?.scrollIntoView({ block: 'start' })}><Icon name="spark" size={16} />Suggestions & formats</button>
          <details className="workspace-fold"><summary>Choose another passage</summary>
            <input type="search" className="input" aria-label="Search transcript" placeholder="Search this recording" value={query} onChange={e => setQuery(e.target.value)} />
            <div className="cue-list">{results.slice(0,100).map(s => <button key={s.first} aria-pressed={first === s.first} onClick={() => select({...s,question})}>
              <b>{clock(d.lines[s.first].start)}</b>{words(s)}</button>)}
              {results.length > 100 && <p className="faint">Showing the first 100 matches. Narrow your search.</p>}
              {!results.length && <p>No matches.</p>}
            </div>
          </details>
          <div className="cluster">
            <button className="btn sm" disabled={first<=d.source.first||last-first>=24} onClick={()=>select({...picked,first:first-1})}>Include previous line</button>
            <button className="btn sm" disabled={first===last} onClick={()=>select({...picked,first:first+1})}>Trim start</button>
          </div>
          <Field label="End of passage"><select className="select" value={last} onChange={e => select({ ...picked, last: Number(e.target.value) })}>
            {d.lines.slice(first,Math.min(first+25,d.source.last+1)).map((s,i) => <option key={i} value={first+i}>{clock(s.end)} · {s.text.slice(0,50)}</option>)}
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
                <b>{clock(d.lines[m.first].start)}</b><span>{words(m)}</span></button>)}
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
          {canRun && d.configured && <details className="workspace-fold"><summary>Enhance or reword</summary>
            <Wording key={first+'-'+last} id={id} d={d} moment={picked} accept={(mode,wording)=>setCopy({mode,wording})}/>
          </details>}
          {copy.wording && <Notice>Accepted {copy.mode} · {copy.wording}</Notice>}
          <strong>What would you like to make?</strong>
          <div className="format-grid">{Object.entries(d.formats).map(([key,label]) => <button className="format" key={key} aria-pressed={chosen.includes(key)}
            disabled={submitting} onClick={() => setChosen(chosen.includes(key) ? chosen.filter(k => k !== key) : [...chosen,key])}>
            <Icon name={icons[key]} size={18} /><span>{label}</span>{chosen.includes(key) && <Icon name="check" size={16} />}</button>)}</div>
          <Field label="Reflection prompt"><select className="select" value={question} onChange={e => pick({ ...picked, question: Number(e.target.value) })}>
            {d.questions.map((q,i) => <option key={i} value={i}>{q}</option>)}
          </select></Field>
          <p className="faint">Drafts use the entire selection or your accepted wording. Each item needs its own approval.</p>
          {issue && <Notice tone="warn">{issue}</Notice>}
          <button className="btn primary" disabled={!chosen.length || submitting || busy} onClick={() => void save()}>{submitting ? 'Preparing…' : 'Prepare ' + chosen.length + (chosen.length === 1 ? ' draft' : ' drafts')}</button>
        </section>
      </div>
    </div>}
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
  const conflict = selected.some(a => selected.some(b => a.id !== b.id && +new Date(a.at) === +new Date(b.at)
    && a.channels.some(channel => b.channels.includes(channel))))
  const invalid = conflict || selected.some(v => !current(v) || !v.channels.length || !v.at || +new Date(v.at) <= Date.now())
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
      {invalid && <p className="muted">{conflict ? 'Two posts share a channel and time. Adjust one time to continue.' : 'Check each selected revision, time and channel.'}</p>}
    </div>}
    <div className="week-grid">{d.items.map(x => {
      const post = content.find(c => c.id === x.id && c.latest_rev === x.rev)
      const v = selected.find(s => s.id === x.id)
      const clip = ['clip','highlight'].includes(x.kind)
      const incomplete = clip && !x.media_id
      const revision = post?.revisions.at(-1)
      const copy = [x.title, revision?.body, ...Object.values(revision?.data?.versions ?? {})].join(' ').toLowerCase()
      const retired = (me.org.church.retired_words ?? '').split('\n').map(s => s.trim()).filter(s => s && copy.includes(s.toLowerCase()))
      const repeated = revision?.body && d.items.some(y => y.id < x.id && y.kind === x.kind && !y.stale &&
        content.find(c => c.id === y.id)?.revisions.at(-1)?.body.trim() === revision.body.trim())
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
        {!!retired.length && <Notice tone="warn">Check retired wording · {retired.join(', ')}. Choose another passage if the wording is part of a direct quote.</Notice>}
        {repeated && <Notice tone="warn">An earlier draft in this format has the same wording.</Notice>}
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
            {x.alternatives?.filter(a => v.channels.includes(a.channel)).map(a =>
              <div key={a.channel} className="stack-s">
                <small>{a.name} · Median seven-day interactions for this format were {a.best.median} at {a.best.hour}:00 over {a.best.days} dates, versus {a.next.median} at {a.next.hour}:00.</small>
                <button className="btn sm" onClick={() => update(x.id, { at: a.at })}>Try {dateShort(a.at, tz)} at {timeOf(a.at, tz)} for this post</button>
              </div>)}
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
