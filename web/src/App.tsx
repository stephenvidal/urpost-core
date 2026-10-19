import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, ApiError, can, type Channel, type Content, type Entry, type Me } from './api'
import { Auth } from './screens/Auth'
import { AddOnsScreen } from './screens/AddOns'
import { AlertsScreen } from './screens/Alerts'
import { BrandScreen } from './screens/BrandVoice'
import { CalendarScreen } from './screens/Calendar'
import { ChannelsScreen, PagePickSheet } from './screens/Channels'
import { ContentScreen } from './screens/Content'
import { LibraryScreen } from './screens/Library'
import { PeopleScreen } from './screens/People'
import { TodayScreen } from './screens/Today'
import { StoreCtx, type Store, type Tab } from './store'
import { Avatar, Icon, type IconName, Toasts, useToast } from './ui'

const TABS: { id: Tab; label: string; icon: IconName; perm?: string }[] = [
  { id: 'today', label: 'Today', icon: 'today' },
  { id: 'content', label: 'Content', icon: 'content' },
  { id: 'calendar', label: 'Calendar', icon: 'calendar' },
  { id: 'library', label: 'Library', icon: 'library' },
  { id: 'channels', label: 'Channels', icon: 'channels', perm: 'channels.manage' },
  { id: 'addons', label: 'Add-ons', icon: 'plug', perm: 'addons.manage' },
  { id: 'people', label: 'People', icon: 'people', perm: 'people.manage' },
]

function useTheme() {
  const [theme, setTheme] = useState<'system' | 'light' | 'dark'>(() => {
    try { return (localStorage.getItem('theme') as 'light' | 'dark') || 'system' } catch { return 'system' }
  })
  useEffect(() => {
    const root = document.documentElement
    if (theme === 'system') root.removeAttribute('data-theme')
    else root.setAttribute('data-theme', theme)
    try { localStorage.setItem('theme', theme) } catch { /* storage may be unavailable */ }
  }, [theme])
  const dark = theme === 'dark' || (theme === 'system' && window.matchMedia('(prefers-color-scheme: dark)').matches)
  return { dark, toggle: () => setTheme(dark ? 'light' : 'dark') }
}

export function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [needsSetup, setNeedsSetup] = useState(false)
  const theme = useTheme()

  const load = useCallback(async () => {
    try {
      setMe(await api.me())
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 401)) throw e
      setNeedsSetup((await api.setupStatus()).needs_setup)
      setMe(null)
    }
  }, [])
  useEffect(() => { void load() }, [load])

  if (me === undefined) return <div className="gate-main" aria-busy="true"><div className="skel" style={{ width: 160, height: 14 }} /></div>
  return (
    <Toasts>
      {me === null
        ? <Auth onDone={load} needsSetup={needsSetup} setNeedsSetup={setNeedsSetup} />
        : <Shell me={me} theme={theme} onSignOut={async () => { await api.logout(); setMe(null) }} />}
    </Toasts>
  )
}

function Shell({ me, theme, onSignOut }: { me: Me; theme: { dark: boolean; toggle: () => void }; onSignOut: () => void }) {
  const [tab, setTab] = useState<Tab>(() => {
    try { return (localStorage.getItem('tab') as Tab) || 'today' } catch { return 'today' }
  })
  const [open, setOpen] = useState<Store['open']>(null)
  const [content, setContent] = useState<Content[]>([])
  const [entries, setEntries] = useState<Entry[]>([])
  const [channels, setChannels] = useState<Channel[]>([])
  const [ready, setReady] = useState(false)
  const [pick, setPick] = useState<string | null>(null)
  const toast = useToast()

  const refresh = useCallback(async () => {
    const [c, e, ch] = await Promise.all([api.content(), api.calendar(), api.channels()])
    setContent(c); setEntries(e); setChannels(ch); setReady(true)
  }, [])
  useEffect(() => { void refresh() }, [refresh])
  useEffect(() => {
    const t = window.setInterval(() => void refresh(), 20_000)  // receipts appear on their own after a send
    return () => window.clearInterval(t)
  }, [refresh])

  // Google and Facebook send the person back here with the outcome in the address; show it once and clear it.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search)
    const connected = q.get('connected'), error = q.get('error'), fbpick = q.get('fbpick'), entry = Number(q.get('entry'))
    if (!connected && !error && !fbpick && !entry) return
    window.history.replaceState(null, '', window.location.pathname)
    if (entry) { setTab('calendar'); setOpen({ entry }); return }  // an alert's link opens what it is about
    setTab('channels')
    if (connected) toast(`${connected} connected`)
    if (error) toast(error, 'bad')
    if (fbpick) setPick(fbpick)
    void refresh()
  }, [toast, refresh])

  const tabs = TABS.filter((t) => !t.perm || can(me, t.perm))
  // Brand voice and Alerts are pages of their own, reached from Add-ons and Content, and from the bell.
  const active = tabs.some((t) => t.id === tab) || tab === 'brand' || tab === 'alerts' ? tab : 'today'
  const lit = active === 'brand' ? (can(me, 'addons.manage') ? 'addons' : 'content') : active
  useEffect(() => { try { localStorage.setItem('tab', active) } catch { /* optional */ } }, [active])

  const needsYou = useMemo(() => {
    const canApprove = can(me, 'content.approve')
    const approvals = canApprove ? content.filter((c) => !c.revisions[c.revisions.length - 1].approved).length : 0
    const problems = entries.filter((e) => ['held', 'failed', 'partial'].includes(e.status) || e.deliveries.some((d) => d.status === 'unknown')).length
    const logins = can(me, 'channels.manage') ? channels.filter((c) => c.status === 'error').length : 0
    return approvals + problems + logins
  }, [me, content, entries, channels])

  const store: Store = {
    me, content, entries, channels, ready, refresh, open,
    go: (t, o) => { setTab(t); setOpen(o ?? null) },
    clearOpen: () => setOpen(null),
  }
  const initials = me.org.name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase()
  const who = me.name || me.email

  return (
    <StoreCtx.Provider value={store}>
      <div className="app">
        <header className="topbar">
          <span className="brand-tile">{initials}</span>
          <span className="org"><strong className="clip">{me.org.name}</strong><span>{me.role}</span></span>
          <button className="icon-btn" aria-label="Alerts" aria-current={active === 'alerts' ? 'page' : undefined} onClick={() => store.go('alerts')}><Icon name="bell" /></button>
          <button className="icon-btn" aria-label={theme.dark ? 'Switch to light' : 'Switch to dark'} onClick={theme.toggle}><Icon name={theme.dark ? 'sun' : 'moon'} /></button>
          <button className="icon-btn" aria-label="Sign out" onClick={onSignOut}><Icon name="out" /></button>
        </header>
        <main className="main" id="main"><div className="page" key={active}>
          {active === 'today' && <TodayScreen />}
          {active === 'content' && <ContentScreen />}
          {active === 'calendar' && <CalendarScreen />}
          {active === 'library' && <LibraryScreen />}
          {active === 'channels' && <ChannelsScreen />}
          {active === 'addons' && <AddOnsScreen />}
          {active === 'people' && <PeopleScreen />}
          {active === 'brand' && <BrandScreen />}
          {active === 'alerts' && <AlertsScreen />}
        </div></main>
        {pick && <PagePickSheet nonce={pick} onClose={() => setPick(null)} onDone={() => { setPick(null); void refresh() }} />}
        <nav className="nav" aria-label="Sections">
          <div className="rail-brand">
            <span className="brand-tile">{initials}</span>
            <span className="org"><strong className="clip">{me.org.name}</strong><span>urPost</span></span>
          </div>
          {tabs.map((t) => (
            <button key={t.id} aria-current={lit === t.id ? 'page' : undefined} onClick={() => store.go(t.id)}>
              <Icon name={t.icon} size={22} />
              <span>{t.label}</span>
              {t.id === 'today' && needsYou > 0 && <span className="badge-dot num" aria-label={`${needsYou} need you`}>{needsYou}</span>}
            </button>
          ))}
          <div className="rail-foot">
            <div className="who"><Avatar name={who} /><span className="stack-s" style={{ minWidth: 0 }}><strong className="clip">{who}</strong><span className="faint">{me.role}</span></span></div>
            <button className="btn sm quiet" style={{ justifyContent: 'flex-start' }} aria-current={active === 'alerts' ? 'page' : undefined} onClick={() => store.go('alerts')}><Icon name="bell" size={18} />Alerts</button>
            <div className="cluster">
              <button className="btn sm quiet" onClick={theme.toggle}><Icon name={theme.dark ? 'sun' : 'moon'} size={18} />{theme.dark ? 'Light' : 'Dark'}</button>
              <button className="btn sm quiet" onClick={onSignOut}><Icon name="out" size={18} />Sign out</button>
            </div>
          </div>
        </nav>
      </div>
    </StoreCtx.Provider>
  )
}
