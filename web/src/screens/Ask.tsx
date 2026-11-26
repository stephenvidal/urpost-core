import { useEffect, useMemo, useState } from 'react'
import { api, can, type AskResult } from '../api'
import type { Open, Tab } from '../store'
import { useStore } from '../store'
import { Icon, Sheet } from '../ui'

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
    <Sheet title="Ask urPost" eyebrow="Search" onClose={onClose}>
      <label className="ask-box">
        <Icon name="search" size={20} />
        <input className="input" autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Find a post, file, schedule, channel or page" aria-label="Search" />
      </label>
      {term.length < 2 && <p className="muted">Type two letters or more. Try a post's title, a word from it, "thumbnail", or "Sunday".</p>}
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
    </Sheet>
  )
}
