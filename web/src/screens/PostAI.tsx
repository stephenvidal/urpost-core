import { useState } from 'react'
import { api, can, type AiAnswer, type AiAsk, type AiPiece, type ContentPlan, type Platform, type PlanBody, type PostAiStatus } from '../api'
import { useStore } from '../store'
import { Field, Icon, Notice, Pill, useDo, useLoad } from '../ui'

/** AI help while writing a post. Everything here is only shown: a person keeps what they want, saving makes a revision,
 *  and an Admin approves that exact revision before anything goes out. */

export const PLATFORMS: Platform[] = ['facebook', 'instagram', 'youtube']
export const PLATFORM_LABEL: Record<Platform, string> = { facebook: 'Facebook', instagram: 'Instagram', youtube: 'YouTube' }
export const PLATFORM_LIMIT: Record<Platform, number> = { facebook: 63206, instagram: 2200, youtube: 5000 }
export const GOAL_LABEL: Record<string, string> = {
  invite: 'Invite', encourage: 'Encourage', announce: 'Announce', recap: 'Share what happened', teach: 'Teach',
  pray: 'Prayer', give: 'Giving', welcome: 'Welcome', other: 'Something else',
}
const HOW_LABEL: Record<string, string> = {
  shorter: 'Shorter', longer: 'Fuller', warmer: 'Warmer', clearer: 'Clearer', energy: 'More energy', calmer: 'Calmer',
  on_brand: 'Sound like us', invite: 'Add an invitation', fix: 'Fix spelling',
}

/** What the AI is told about the post besides its words: the post itself (when saved) or the plan being made. */
export type AiContext = { content_id?: number; plan?: PlanBody; media_id?: number | null }

// One answer serves every AI box on the screen; it is asked again after a minute (a key added meanwhile shows up).
let cached: { at: number; p: Promise<PostAiStatus> } | null = null
export function usePostAi() {
  return useLoad(() => {
    if (!cached || Date.now() - cached.at > 60_000) cached = { at: Date.now(), p: api.postAiStatus().catch((e) => { cached = null; throw e }) }
    return cached.p
  })
}

/** The one line that stands in for the AI tools when there is no key or the month's limit is reached. */
export function AiUnavailable({ status }: { status: PostAiStatus }) {
  const { me, go } = useStore()
  const admin = can(me, 'library.settings')
  if (status.configured && !status.over_cap) return null
  return (
    <Notice>
      <span className="stack-s">
        <span><Icon name="spark" size={14} /> {status.configured
          ? `This month's AI limit ($${status.monthly_cap.toFixed(2)}) is used up, so AI writing is off until next month.`
          : 'AI writing is ready once an AI key is added.'} {admin ? '' : 'An owner or admin can do that in Settings › AI providers › Writing.'}</span>
        {admin && <span><button type="button" className="btn sm" onClick={() => go('askai')}>{status.configured ? 'Raise the limit' : 'Add an AI key'}</button></span>}
      </span>
    </Notice>
  )
}

function Checks({ p }: { p: Partial<AiPiece> }) {
  return (
    <>
      {(p.gaps?.length ?? 0) > 0 && <span className="ai-flag">Fill in {p.gaps!.join(', ')} before approving: the AI doesn't guess facts.</span>}
      {(p.avoid?.length ?? 0) > 0 && <span className="ai-flag">Uses a word your brand voice avoids: {p.avoid!.join(', ')}.</span>}
    </>
  )
}

const withTags = (text: string, tags: string[]) => (tags.length ? `${text.trimEnd()}\n\n${tags.join(' ')}` : text)

/** "What is it about?" → three different options to start from. */
export function AiWrite({ ctx, platforms, onUse }: { ctx: AiContext; platforms: Platform[]; onUse: (text: string) => void }) {
  const status = usePostAi()
  const [idea, setIdea] = useState('')
  const [ans, setAns] = useState<AiAnswer | null>(null)
  const { busy, run } = useDo()
  if (!status.data) return null
  if (!status.data.configured || status.data.over_cap) return <AiUnavailable status={status.data} />
  const ask = async () => {
    const r = await run(() => api.postAi({ task: 'write', idea, platforms, ...ctx }))
    if (r) setAns(r)
  }
  return (
    <div className="ai-box stack-s ai-write">
      <span className="eyebrow"><Icon name="spark" size={14} /> Write with AI{status.data.brand_rev ? ` · in your brand voice (version ${status.data.brand_rev})` : ''}</span>
      <Field label="What is it about?">
        <textarea className="textarea" rows={3} value={idea} onChange={(e) => setIdea(e.target.value)} maxLength={2000} aria-label="What is it about?"
          placeholder="e.g. Christmas Eve candlelight service, Dec 24 at 7 PM, families welcome, free hot chocolate after" />
      </Field>
      <p className="faint">Put in the facts you want used: day, time, place, link. The AI leaves a [gap] for anything it wasn't told.</p>
      <div className="cluster">
        <button type="button" className="btn primary" disabled={busy || idea.trim().length < 3} onClick={() => void ask()}>
          <Icon name="spark" size={18} />{busy ? 'Writing…' : ans ? 'Write new options' : 'Write options'}
        </button>
      </div>
      {ans?.options && (
        <div className="ai-opts">
          {ans.options.map((o, i) => <AiOption key={i} o={o} extra={ans.hashtags ?? []} onUse={onUse} />)}
        </div>
      )}
    </div>
  )
}

function AiOption({ o, extra, onUse }: { o: AiPiece & { label: string }; extra: string[]; onUse: (text: string) => void }) {
  const all = [...o.tags, ...extra.filter((t) => !o.tags.some((x) => x.toLowerCase() === t.toLowerCase()))]
  const [on, setOn] = useState<string[]>(o.tags)
  return (
    <div className="ai-opt stack-s">
      <span className="spread"><span className="row-title">{o.label}</span><button type="button" className="btn sm primary" onClick={() => onUse(withTags(o.text, on))}>Use this</button></span>
      <span className="ai-text">{o.text}</span>
      {all.length > 0 && <TagPicker tags={all} on={on} setOn={setOn} />}
      <Checks p={o} />
    </div>
  )
}

function TagPicker({ tags, on, setOn }: { tags: string[]; on: string[]; setOn: (t: string[]) => void }) {
  return (
    <span className="cluster tags" role="group" aria-label="Hashtags">
      {tags.map((t) => <button type="button" key={t} className="chip-btn sm" aria-pressed={on.includes(t)} onClick={() => setOn(on.includes(t) ? on.filter((x) => x !== t) : [...on, t])}>{t}</button>)}
    </span>
  )
}

/** Tools under a text box: rewrite it a chosen way, suggest opening lines, suggest hashtags. */
export function AiTools({ text, setText, ctx, platforms }: { text: string; setText: (t: string) => void; ctx: AiContext; platforms: Platform[] }) {
  const status = usePostAi()
  const [ans, setAns] = useState<AiAnswer | null>(null)
  const [hint, setHint] = useState('')
  const [asking, setAsking] = useState(false)
  const [on, setOn] = useState<string[]>([])
  const { busy, run } = useDo()
  if (!status.data) return null
  if (!status.data.configured || status.data.over_cap) return <AiUnavailable status={status.data} />
  const go = async (b: Omit<AiAsk, 'text'>) => {
    const r = await run(() => api.postAi({ ...b, text, platforms: platforms.length === 1 ? platforms : [], ...ctx }))
    if (r) { setAns(r); setOn(r.task === 'rewrite' ? r.tags ?? [] : r.hashtags ?? []) }
  }
  const empty = text.trim().length < 3
  return (
    <div className="ai-tools stack-s">
      <span className="eyebrow"><Icon name="spark" size={14} /> Improve with AI</span>
      <div className="cluster" role="group" aria-label="Rewrite">
        {Object.entries(HOW_LABEL).map(([k, label]) => (
          <button type="button" key={k} className="chip-btn sm" disabled={busy || empty} onClick={() => void go({ task: 'rewrite', how: k })}>{label}</button>
        ))}
        <button type="button" className="chip-btn sm" disabled={busy || empty} aria-pressed={asking} onClick={() => setAsking(!asking)}>Other…</button>
        <button type="button" className="chip-btn sm" disabled={busy || empty} onClick={() => void go({ task: 'hooks' })}>Opening lines</button>
        <button type="button" className="chip-btn sm" disabled={busy || empty} onClick={() => void go({ task: 'hashtags' })}>Hashtags</button>
      </div>
      {asking && (
        <div className="cluster">
          <input className="input grow" value={hint} maxLength={300} onChange={(e) => setHint(e.target.value)} placeholder="e.g. mention there is parking at the back" aria-label="How to change it" />
          <button type="button" className="btn sm" disabled={busy || empty || hint.trim().length < 3} onClick={() => void go({ task: 'rewrite', hint })}>Rewrite</button>
        </div>
      )}
      {empty && <span className="faint">Write a few words first (or use Write with AI), then improve them here.</span>}
      {busy && <span className="faint">Asking the AI…</span>}
      {ans && !busy && (
        <div className="ai-box stack-s">
          {ans.task === 'rewrite' && <>
            <span className="spread"><span className="row-title">Suggested{ans.note ? `: ${ans.note}` : ''}</span><button type="button" className="btn sm quiet" onClick={() => setAns(null)}>Close</button></span>
            <span className="ai-text">{ans.text}</span>
            {(ans.tags?.length ?? 0) > 0 && <TagPicker tags={ans.tags!} on={on} setOn={setOn} />}
            <Checks p={ans} />
            <div className="cluster">
              <button type="button" className="btn sm primary" onClick={() => { setText(withTags(ans.text ?? '', on)); setAns(null) }}>Use this</button>
              <button type="button" className="btn sm" onClick={() => setAns(null)}>Keep mine</button>
            </div>
          </>}
          {ans.task === 'hooks' && <>
            <span className="spread"><span className="row-title">Opening lines</span><button type="button" className="btn sm quiet" onClick={() => setAns(null)}>Close</button></span>
            <span className="faint">Tap one to put it at the top.</span>
            <div className="stack-s">{(ans.hooks ?? []).map((h) => (
              <button type="button" key={h} className="ai-hook" onClick={() => { setText(`${h}\n\n${text.trimStart()}`); setAns(null) }}>{h}</button>
            ))}</div>
          </>}
          {ans.task === 'hashtags' && <>
            <span className="spread"><span className="row-title">Hashtags</span><button type="button" className="btn sm quiet" onClick={() => setAns(null)}>Close</button></span>
            {ans.note && <span className="faint">{ans.note}</span>}
            {(ans.hashtags?.length ?? 0) > 0 && <>
              <TagPicker tags={ans.hashtags!} on={on} setOn={setOn} />
              <div><button type="button" className="btn sm primary" disabled={!on.length} onClick={() => { setText(withTags(text, on.filter((t) => !text.includes(t)))); setAns(null) }}>Add {on.length || ''} to the end</button></div>
            </>}
          </>}
        </div>
      )}
    </div>
  )
}

/** Words for one platform where they should differ from the main text. Approved together with the post. */
export function VersionsEditor({ text, versions, setVersions, platforms, ctx }: {
  text: string; versions: Partial<Record<Platform, string>>; setVersions: (v: Partial<Record<Platform, string>>) => void; platforms: Platform[]; ctx: AiContext
}) {
  const status = usePostAi()
  const [pick, setPick] = useState<Platform[]>(platforms.length ? platforms : ['facebook', 'instagram'])
  const [notes, setNotes] = useState<Partial<Record<Platform, AiPiece>>>({})
  const { busy, run } = useDo()
  const ai = !!status.data?.configured && !status.data.over_cap
  const have = PLATFORMS.filter((p) => versions[p] !== undefined)
  const make = async () => {
    const r = await run(() => api.postAi({ task: 'versions', text, platforms: pick, ...ctx }))
    if (!r?.versions) return
    const next = { ...versions }
    for (const [p, piece] of Object.entries(r.versions) as [Platform, AiPiece][]) next[p] = withTags(piece.text, piece.tags)
    setVersions(next)
    setNotes(r.versions)
  }
  return (
    <div className="stack-s">
      <span className="eyebrow">A version for each platform</span>
      <p className="faint">Optional. Without one, every channel gets the main text. A version is approved together with the post.</p>
      <div className="cluster" role="group" aria-label="Platforms">
        {PLATFORMS.map((p) => <button type="button" key={p} className="chip-btn sm" aria-pressed={pick.includes(p)} onClick={() => setPick(pick.includes(p) ? pick.filter((x) => x !== p) : [...pick, p])}>{PLATFORM_LABEL[p]}</button>)}
      </div>
      <div className="cluster">
        {ai && <button type="button" className="btn sm" disabled={busy || !pick.length || text.trim().length < 3} onClick={() => void make()}><Icon name="spark" size={16} />{busy ? 'Writing…' : 'Write versions with AI'}</button>}
        {pick.filter((p) => versions[p] === undefined).map((p) => <button type="button" key={p} className="btn sm quiet" onClick={() => setVersions({ ...versions, [p]: text })}>Write my own for {PLATFORM_LABEL[p]}</button>)}
      </div>
      {have.map((p) => {
        const v = versions[p] ?? ''
        const over = v.length > PLATFORM_LIMIT[p]
        return (
          <div key={p} className="stack-s ai-version">
            <span className="spread"><span className="row-title">{PLATFORM_LABEL[p]}</span><span className="cluster"><Pill tone={over ? 'bad' : ''}>{v.length.toLocaleString()} / {PLATFORM_LIMIT[p].toLocaleString()}</Pill>
              <button type="button" className="btn sm quiet" onClick={() => { const n = { ...versions }; delete n[p]; setVersions(n) }}>Remove</button></span></span>
            <textarea className="textarea" rows={5} value={v} onChange={(e) => setVersions({ ...versions, [p]: e.target.value })} aria-label={`${PLATFORM_LABEL[p]} version`} />
            {notes[p] && <Checks p={notes[p]!} />}
          </div>
        )
      })}
    </div>
  )
}

/** Goal, dates and platforms: the plan a post written on its own belongs to. */
export function PlanFields({ plan, setPlan }: { plan: PlanBody; setPlan: (p: PlanBody) => void }) {
  return (
    <div className="stack-s">
      <div className="field"><span>What is it for?</span>
        <div className="cluster" role="group" aria-label="Goal">
          {Object.entries(GOAL_LABEL).map(([k, label]) => <button type="button" key={k} className="chip-btn sm" aria-pressed={plan.goal === k} onClick={() => setPlan({ ...plan, goal: k })}>{label}</button>)}
        </div>
      </div>
      <div className="two">
        <Field label="Post from"><input className="input" type="date" value={plan.starts_on ?? ''} onChange={(e) => setPlan({ ...plan, starts_on: e.target.value || null })} /></Field>
        <Field label="Until"><input className="input" type="date" value={plan.ends_on ?? ''} min={plan.starts_on ?? undefined} onChange={(e) => setPlan({ ...plan, ends_on: e.target.value || null })} /></Field>
      </div>
      <div className="field"><span>Where it goes</span>
        <div className="cluster" role="group" aria-label="Where it goes">
          {PLATFORMS.map((p) => { const on = (plan.channels ?? []).includes(p); return <button type="button" key={p} className="chip-btn sm" aria-pressed={on} onClick={() => setPlan({ ...plan, channels: on ? (plan.channels ?? []).filter((x) => x !== p) : [...(plan.channels ?? []), p] })}>{PLATFORM_LABEL[p]}</button> })}
        </div>
      </div>
    </div>
  )
}

const day = (s: string) => new Date(`${s}T12:00:00`).toLocaleDateString('en-US', { month: 'short', day: 'numeric' })

export function planLine(p: ContentPlan): string {
  const dates = p.starts_on && p.ends_on ? (p.starts_on === p.ends_on ? day(p.starts_on) : `${day(p.starts_on)} to ${day(p.ends_on)}`) : p.starts_on ? `from ${day(p.starts_on)}` : p.ends_on ? `until ${day(p.ends_on)}` : ''
  return [p.goal !== 'other' ? GOAL_LABEL[p.goal] ?? p.goal : '', dates, p.channels.map((c) => PLATFORM_LABEL[c as Platform] ?? c).join(', ')].filter(Boolean).join(' · ')
}

/** The saved versions, shown under the post's main text. */
export function VersionsView({ data }: { data: Record<string, unknown> }) {
  const v = (data?.versions ?? {}) as Partial<Record<Platform, string>>
  const have = PLATFORMS.filter((p) => typeof v[p] === 'string')
  if (!have.length) return null
  return (
    <div className="stack-s">
      {have.map((p) => (
        <div key={p} className="ai-version stack-s">
          <span className="eyebrow">{PLATFORM_LABEL[p]} version</span>
          <span className="ai-text">{v[p]}</span>
        </div>
      ))}
    </div>
  )
}
