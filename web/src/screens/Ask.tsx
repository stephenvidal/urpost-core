import { useEffect, useMemo, useState } from 'react'
import { api, can, type AskPlan, type AskResult, type AskView } from '../api'
import type { Open, Tab } from '../store'
import { useStore } from '../store'
import { Icon, Notice, Sheet, useDo } from '../ui'

type Page = { title: string; tab: Tab; words: string; perm?: string; open?: Open }

/** Places to jump to. Matched on the client: no server call, and nothing a person can't open is listed. */
const PAGES: Page[] = [
  { title: 'Home', tab: 'today', words: 'home today ready to air this week' },
  { title: 'Services', tab: 'services', words: 'services upcoming past calendar dates' },
  { title: 'Schedules', tab: 'services', words: 'schedules weekly recurring series', open: { view: 'schedules' } },
  { title: 'Posts', tab: 'content', words: 'posts content board approve drafts' },
  { title: 'Studio', tab: 'library', words: 'studio library files designs thumbnails pictures upload' },
  { title: 'Brand voice', tab: 'brand', words: 'brand voice tone words avoid hashtags sign-off' },
  { title: 'Channels', tab: 'channels', words: 'channels youtube facebook instagram logins website player', perm: 'channels.manage' },
  { title: 'Team', tab: 'people', words: 'team people members roles invite', perm: 'people.manage' },
  { title: 'Streambox', tab: 'streambox', words: 'streambox record box rtmp key' },
  { title: 'AI pictures', tab: 'pictures', words: 'ai pictures images generated key faces limit', perm: 'library.settings' },
  { title: 'Alerts', tab: 'alerts', words: 'alerts telegram email notifications' },
  { title: 'Add-ons', tab: 'addons', words: 'add-ons addons transcripts clips ai drafts nas', perm: 'addons.manage' },
  { title: 'Appearance', tab: 'appearance', words: 'appearance theme light dark colours' },
  { title: 'Recently removed', tab: 'bin', words: 'recently removed bin restore deleted undo' },
  { title: 'Settings', tab: 'settings', words: 'settings' },
]

export function AskSheet({ onClose }: { onClose: () => void }) {
  const { me, go } = useStore()
  const [q, setQ] = useState('')
  const [res, setRes] = useState<AskResult | null>(null)
  const [err, setErr] = useState('')
  const term = q.trim().toLowerCase()
  const [ai, setAi] = useState<AskView | null>(null)
  const [plan, setPlan] = useState<AskPlan | null>(null)
  const { busy, run } = useDo()
  const mayPlan = can(me, 'library.write')
  useEffect(() => { if (mayPlan) api.askAi().then(setAi).catch(() => setAi(null)) }, [mayPlan])
  const ask = async () => {
    const r = await run(() => api.askPlan(q.trim()), '')
    if (r) { setPlan(r); setAi(r) }
  }

  useEffect(() => {
    if (term.length < 2) { setRes(null); setErr(''); return }
    let live = true
    const t = window.setTimeout(() => {
      api.ask(q.trim()).then((r) => { if (live) { setRes(r); setErr('') } }).catch((e: unknown) => { if (live) setErr(e instanceof Error ? e.message : String(e)) })
    }, 200)
    return () => { live = false; window.clearTimeout(t) }
  }, [q, term.length])

  const pages = useMemo(() => (term ? PAGES.filter((p) => (!p.perm || can(me, p.perm)) && (p.title + ' ' + p.words).toLowerCase().includes(term)).slice(0, 5) : []), [term, me])
  const jump = (tab: Tab, open?: Open | null) => { onClose(); go(tab, open ?? undefined) }
  const groups = res && res.q === q.trim() ? res.groups : []
  const empty = term.length >= 2 && res?.q === q.trim() && !groups.length && !pages.length

  return (
    <Sheet title="Ask urPost" eyebrow={plan ? 'Plan' : 'Search'} onClose={onClose}>
      {plan && <PlanView plan={plan} onChange={setPlan} onBack={() => { setPlan(null) }} />}
      {!plan && <>
      <label className="ask-box">
        <Icon name="search" size={20} />
        <input className="input" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a post, file, schedule, channel or page" aria-label="Search" />
      </label>
      {term.length < 2 && <p className="muted">Type two letters or more. Try a post's title, a word from it, "thumbnail", or the name of a service.</p>}
      {err && <p className="muted">Search didn't work: {err}</p>}
      {pages.length > 0 && (
        <section><div className="h-sec"><h2>Go to</h2></div>
          <div className="list">
            {pages.map((p) => <button key={p.title} className="row" onClick={() => jump(p.tab, p.open)}><span className="row-main"><span className="row-title">{p.title}</span></span><span className="chev"><Icon name="chevron" size={20} /></span></button>)}
          </div>
        </section>
      )}
      {groups.map((g) => (
        <section key={g.name}><div className="h-sec"><h2>{g.name}</h2></div>
          <div className="list">
            {g.items.map((i) => (
              <button key={`${g.name}${i.id}`} className="row" onClick={() => jump(i.go.tab as Tab, i.go.open as Open | null)}>
                <span className="row-main"><span className="row-title clip">{i.title}</span><span className="faint clip">{i.detail}</span></span>
                <span className="chev"><Icon name="chevron" size={20} /></span>
              </button>
            ))}
          </div>
        </section>
      ))}
      {empty && <p className="muted">Nothing matches "{q.trim()}".</p>}
      {mayPlan && ai?.configured && q.trim().split(/\s+/).length >= 3 && (
        <div className="ask-do">
          <p className="muted">Or ask for it in your own words. urPost proposes a plan; nothing happens until you tap Do it, and you can undo it.</p>
          <button className="btn primary" disabled={busy} onClick={() => void ask()}>{busy ? 'Thinking…' : 'Make a plan'}</button>
          <span className="faint">${ai.spent.toFixed(2)} of ${ai.monthly_cap.toFixed(2)} used this month</span>
        </div>
      )}
      {mayPlan && ai && !ai.configured && term.split(/\s+/).length >= 3 && can(me, 'library.settings') && (
        <p className="faint">To ask in your own words, add an AI key in Settings › AI providers › Writing.</p>
      )}
      </>}
    </Sheet>
  )
}

const DONE_WORD: Record<string, string> = { done: 'Done', undone: 'Undone', failed: 'Didn\'t work', skipped: 'Not done', proposed: '' }

function PlanView({ plan, onChange, onBack }: { plan: AskPlan; onChange: (p: AskPlan) => void; onBack: () => void }) {
  const { busy, run } = useDo()
  const doable = plan.steps.filter((s) => s.ok).length
  return (
    <>
      <p className="muted">“{plan.text}”</p>
      {plan.say && <p>{plan.say}</p>}
      {plan.steps.length > 0 && (
        <div className="list">
          {plan.steps.map((s, i) => (
            <div className="row" key={i} style={{ cursor: 'default' }}>
              <span className="row-main">
                <span className="row-title">{s.label}</span>
                {!s.ok && <span className="faint">Can't do this: {s.why}</span>}
                {s.error && <span className="faint">{s.error}</span>}
              </span>
              {DONE_WORD[s.status] && <span className={`pill ${s.status === 'done' ? 'ok' : s.status === 'failed' ? 'bad' : ''}`}>{DONE_WORD[s.status]}</span>}
            </div>
          ))}
        </div>
      )}
      {plan.ignored > 0 && <Notice>{plan.ignored === 1 ? 'One thing it suggested isn\'t' : `${plan.ignored} things it suggested aren't`} something Ask can do. Ask never approves, goes live, ends a stream, removes people or channels, or deletes for good.</Notice>}
      {plan.steps.length === 0 && <Notice>No steps. Try asking for something like “skip next week’s service” or “pause the Bible study schedule”.</Notice>}
      <div className="cluster">
        {plan.status === 'proposed' && doable > 0 && <button className="btn primary" disabled={busy} onClick={async () => { const r = await run(() => api.doPlan(plan.id), 'Done'); if (r) onChange(r) }}>Do it</button>}
        {plan.status === 'proposed' && <button className="btn" disabled={busy} onClick={async () => { await run(() => api.dismissPlan(plan.id), ''); onBack() }}>Not now</button>}
        {plan.status === 'done' && plan.steps.some((s) => s.status === 'done') && <button className="btn" disabled={busy} onClick={async () => { const r = await run(() => api.undoPlan(plan.id), 'Undone'); if (r) onChange(r) }}>Undo</button>}
        {plan.status !== 'proposed' && <button className="btn quiet" onClick={onBack}>Close</button>}
      </div>
      {plan.status === 'done' && <span className="faint">Recorded in the activity log. Undo puts everything back as it was.</span>}
    </>
  )
}
