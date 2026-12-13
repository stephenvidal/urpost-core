import { Component, lazy, Suspense, type ReactNode, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, ApiError, can, roleLabel, type Channel, type Content, type Entry, type Me } from './api'
import { Auth } from './screens/Auth'
import { BUILD } from './build'
import { StagingRibbon } from './staging'
import { CreateScreen, InsightsScreen, DemoTools } from './workspace/Workspace'
import { TodayScreen } from './screens/Today'
import { setStandIns } from './design/standins'
import { back, hasUnsaved, initHistory, onRoute, pushRoute, replaceRoute, type Route } from './nav'
import { StoreCtx, needsPerson, type Store, type Tab } from './store'
import { applyLook, clearLegacy, DEFAULT_ORG, DEFAULT_PREFS, legacyChoice, loadLook, resolveMode, type Look, type OrgLook, type Prefs } from './theme'
import { Avatar, Icon, type IconName, Logo, Notice, Skeleton, OrgMark, Toasts, useToast } from './ui'

// Home and the on-air status are available immediately. The other screens load on demand.
const AddOnsScreen = lazy(() => import('./screens/AddOns').then(m => ({ default: m.AddOnsScreen })))
const AlertsScreen = lazy(() => import('./screens/Alerts').then(m => ({ default: m.AlertsScreen })))
const ServicesScreen = lazy(() => import('./screens/Calendar').then(m => ({ default: m.ServicesScreen })))
const AccountScreen = lazy(() => import('./screens/Settings').then(m => ({ default: m.AccountScreen })))
const BinScreen = lazy(() => import('./screens/Settings').then(m => ({ default: m.BinScreen })))
const SettingsScreen = lazy(() => import('./screens/Settings').then(m => ({ default: m.SettingsScreen })))
const SharesScreen = lazy(() => import('./screens/Share').then(m => ({ default: m.SharesScreen })))
const AppearanceScreen = lazy(() => import('./screens/Appearance').then(m => ({ default: m.AppearanceScreen })))
const ChannelsScreen = lazy(() => import('./screens/Channels').then(m => ({ default: m.ChannelsScreen })))
const PagePickSheet = lazy(() => import('./screens/Channels').then(m => ({ default: m.PagePickSheet })))
const ContentScreen = lazy(() => import('./screens/Content').then(m => ({ default: m.ContentScreen })))
const StudioScreen = lazy(() => import('./screens/Studio').then(m => ({ default: m.StudioScreen })))
const PeopleScreen = lazy(() => import('./screens/People').then(m => ({ default: m.PeopleScreen })))
const InstallationScreen = lazy(() => import('./workspace/Installation').then(m => ({ default: m.InstallationScreen })))
const TeachingScreen = lazy(() => import('./workspace/Teaching').then(m => ({ default: m.TeachingScreen })))
const WeekScreen = lazy(() => import('./workspace/Week').then(m => ({ default: m.WeekScreen })))
const PracticeScreen = lazy(() => import('./workspace/Operations').then(m => ({ default: m.PracticeScreen })))
const LiveRoomScreen = lazy(() => import('./screens/LiveRoom').then(m => ({ default: m.LiveRoomScreen })))
const StreamboxScreen = lazy(() => import('./screens/Streambox').then(m => ({ default: m.StreamboxScreen })))
const AskSheet = lazy(() => import('./screens/Ask').then(m => ({ default: m.AskSheet })))
const ChurchScreen = lazy(() => import('./screens/Church').then(m => ({ default: m.ChurchScreen })))
const ServicePage = lazy(() => import('./screens/ServicePage').then(m => ({ default: m.ServicePage })))
const AIProvidersScreen = lazy(() => import('./screens/Hubs').then(m => ({ default: m.AIProvidersScreen })))
const HealthScreen = lazy(() => import('./screens/Hubs').then(m => ({ default: m.HealthScreen })))
const PresetsScreen = lazy(() => import('./screens/Hubs').then(m => ({ default: m.PresetsScreen })))

// A deploy can retire a hashed asset while this tab is open. Keep navigation and local drafts intact.
class ScreenBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() {
    if (this.state.failed) return <Notice tone="warn">This screen couldn’t open. Check the connection and refresh after saving your work. <button className="btn sm" onClick={() => window.location.reload()}>Refresh app</button></Notice>
    return <Suspense fallback={<div role="status" aria-label="Loading screen"><Skeleton rows={3} /></div>}>{this.props.children}</Suspense>
  }
}

/** The five spaces. Pages that belong to a space (the calendar, Channels, Team…) light their space in the bar. */
const SPACES: { id: Tab; label: string; icon: IconName; pages: Tab[] }[] = [
  { id: 'today', label: 'Home', icon: 'home', pages: ['today'] },
  { id: 'services', label: 'Services', icon: 'broadcast', pages: ['services', 'live', 'service', 'practice'] },
  { id: 'create', label: 'Create', icon: 'compose', pages: ['create', 'content', 'library', 'week', 'teaching'] },
  { id: 'calendar', label: 'Calendar', icon: 'calendar', pages: ['calendar'] },
  { id: 'insights', label: 'Insights', icon: 'insights', pages: ['insights'] },
  { id: 'settings', label: 'Settings', icon: 'settings', pages: ['settings', 'account', 'channels', 'addons', 'people', 'streambox', 'alerts', 'appearance', 'bin', 'church', 'shares', 'presets', 'ai', 'health', 'pilot'] },
]
const TITLES: Partial<Record<Tab, string>> = {
  today: 'Home', services: 'Services', calendar: 'Calendar', create: 'Create', week: 'Weekly studio', teaching: 'Teaching archive', insights: 'Insights', practice: 'Rehearsal', live: 'Control room', content: 'Posts', library: 'Studio', settings: 'Settings',
  account: 'Your account', church: 'Church details', cinematic: 'Cinematic Bible study', program: 'Intro and closing', channels: 'Channels', addons: 'Add-ons', people: 'Team', brand: 'Brand voice', streambox: 'Streambox', pictures: 'AI pictures',
  askai: 'Ask urPost', alerts: 'Alerts', cutover: 'Ready for a real service?', backups: 'Backups', appearance: 'Appearance', bin: 'Recently removed', shares: 'Shared links', limits: 'Limits and status', storage: 'Storage',
  service: 'Service', presets: 'Service presets', ai: 'AI providers', health: 'Storage and health', pilot: 'Church operations',
}
/** Pages that moved in the new layout (Dec 2026): an old link, a remembered page or a Get set up step still lands in the
 *  right place, on the right part of the page that holds it now. */
const MOVED: Partial<Record<Tab, [Tab, Store['open']]>> = {
  limits: ['health', { sub: 'status' }], storage: ['health', { sub: 'storage' }], backups: ['health', { sub: 'backups' }], cutover: ['health', { sub: 'ready' }],
  askai: ['ai', { sub: 'writing' }], pictures: ['ai', { sub: 'pictures' }],
  program: ['presets', { sub: 'program' }], blackouts: ['presets', { sub: 'blackouts' }], cinematic: ['presets', { sub: 'cinematic' }],
  brand: ['library', { studio: 'voice' }],
}
const PAGE_PERM: Partial<Record<Tab, string>> = { pilot: 'organization.manage', teaching: 'content.approve', week: 'content.write', channels: 'channels.manage', addons: 'addons.manage', people: 'people.manage', church: 'library.settings', shares: 'library.write', ai: 'library.settings', health: 'limits.read' }

/** The look: the church's colour and fonts (from /api/auth/me, so everyone gets them on their next load) plus this person's
 *  own mode, text size and motion. `preview` shows an unsaved church look on the Appearance page only. */
function useTheme(me: Me | null | undefined) {
  const [look, setLook] = useState<Look>(loadLook)
  const [preview, setPreview] = useState<OrgLook | null>(null)
  const tz = me?.org.timezone ?? Intl.DateTimeFormat().resolvedOptions().timeZone
  const served = me?.org.appearance, servedPrefs = me?.prefs
  useEffect(() => { if (served && servedPrefs) setLook({ org: { ...DEFAULT_ORG, ...served }, prefs: { ...DEFAULT_PREFS, ...servedPrefs } }) }, [served, servedPrefs])
  // An earlier per-device mode (before the style guide) is carried over once, then forgotten.
  useEffect(() => {
    if (!servedPrefs) return
    const old = legacyChoice()
    if (!old) return
    clearLegacy()
    if (old.mode !== 'auto' && servedPrefs.mode === 'auto') void api.savePrefs({ mode: old.mode }).then((p) => setLook((l) => ({ ...l, prefs: p }))).catch(() => undefined)
  }, [servedPrefs])
  const shown: Look = { org: preview ?? look.org, prefs: look.prefs }
  useEffect(() => {
    applyLook(shown, tz)
    if (shown.prefs.mode !== 'auto') return
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const on = () => applyLook(shown, tz)
    mq.addEventListener('change', on)
    return () => mq.removeEventListener('change', on)
  }, [shown.org, shown.prefs, tz])  // eslint-disable-line react-hooks/exhaustive-deps
  const dark = resolveMode(look.prefs.mode) === 'dark'
  /** A person's own look: shown at once, then saved to their account (nobody else's changes). */
  const setPrefs = (patch: Partial<Prefs>) => {
    setLook((l) => ({ ...l, prefs: { ...l.prefs, ...patch } }))
    if (me) void api.savePrefs(patch).catch(() => undefined)
  }
  return { look, shown, dark, setPrefs, preview, setPreview, toggle: () => setPrefs({ mode: dark ? 'light' : 'dark' }) }
}
export type ThemeCtl = ReturnType<typeof useTheme>

export function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [setup, setSetup] = useState<{needs_setup: boolean; slug?: string; code_required?: boolean}>({ needs_setup: false })
  const theme = useTheme(me)

  const load = useCallback(async () => {
    if (new URLSearchParams(window.location.search).get('invite')) { setMe(null); return }  // an invite link opens the join page
    try {
      setMe(await api.me())
    } catch (e) {
      if (!(e instanceof ApiError && e.status === 401)) throw e
      setSetup(await api.setupStatus())
      setMe(null)
    }
  }, [])
  useEffect(() => { void load() }, [load])

  if (me === undefined) return <div className="gate-main splash" aria-busy="true" aria-label="Loading"><Logo size={56} /></div>
  return (
    <Toasts>
      {me === null
        ? <Auth onDone={load} needsSetup={setup.needs_setup} slug={setup.slug} codeRequired={setup.code_required} />
        : <Shell me={me} reloadMe={load} theme={theme} onSignOut={async () => { await api.logout(); setMe(null) }} />}
      <span className="build-badge" aria-label="App version">{BUILD}</span>
      <StagingRibbon />
    </Toasts>
  )
}

/** Back reached the end of the app's own pages, or a page with unsaved work: ask instead of leaving. */
function LeaveDialog({ kind, onStay, onLeave }: { kind: 'exit' | 'unsaved'; onStay: () => void; onLeave: () => void }) {
  const stay = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    stay.current?.focus()
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onStay()
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [onStay])
  const exit = kind === 'exit'
  return (
    <div className="studio-confirm leave" role="alertdialog" aria-modal="true" aria-label={exit ? 'Leave urPost?' : 'Unsaved changes'}>
      <div className="card pad stack">
        <strong className="h-card">{exit ? 'Leave urPost?' : 'Leave without saving?'}</strong>
        <p className="muted" style={{ margin: 0 }}>{exit ? 'You are at the first page. Going back again leaves the app.' : 'You have changes that are not saved. They will be lost.'}</p>
        <div className="cluster">
          <button className="btn primary" ref={stay} onClick={onStay}>{exit ? 'Stay in urPost' : 'Keep editing'}</button>
          <button className="btn" onClick={onLeave}>{exit ? 'Leave' : 'Leave without saving'}</button>
        </div>
      </div>
    </div>
  )
}

// The commit this build was made from (set by the image build; "dev" when built by hand). Shown on every page.

function Shell({ me, reloadMe, theme, onSignOut }: { me: Me; reloadMe: () => Promise<void>; theme: ThemeCtl; onSignOut: () => void }) {
  setStandIns(me.org.church)  // template stand-in words follow the church's own service name, speaker and time
  // Back walks the app's own pages (see nav.ts); the first page of a visit is the one used last time.
  const [start] = useState<Route>(() => {
    let tab = 'today'
    try { tab = localStorage.getItem('tab') || 'today' } catch { /* optional */ }
    const moved = MOVED[tab as Tab]
    return initHistory(moved ? { tab: moved[0], open: moved[1] } : { tab, open: null })
  })
  const [tab, setTab] = useState<Tab>(start.tab as Tab)
  const [open, setOpen] = useState<Store['open']>(start.open as Store['open'])
  const [prompt, setPrompt] = useState<'exit' | 'unsaved' | null>(null)
  const shown = useRef<Route>(start)       // the page on screen now
  const promptRef = useRef(prompt); promptRef.current = prompt
  const exiting = useRef(false), discard = useRef(false)
  const show = useCallback((t: Tab, o: Store['open']) => { shown.current = { tab: t, open: o }; setTab(t); setOpen(o) }, [])
  const [content, setContent] = useState<Content[]>([])
  const [entries, setEntries] = useState<Entry[]>([])
  const [channels, setChannels] = useState<Channel[]>([])
  const [ready, setReady] = useState(false)
  const [pick, setPick] = useState<string | null>(null)
  const [asking, setAsking] = useState(false)
  useEffect(() => {  // Ctrl K (Cmd K on a Mac) opens Ask anywhere
    const key = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setAsking(true) } }
    document.addEventListener('keydown', key)
    return () => document.removeEventListener('keydown', key)
  }, [])
  const toast = useToast()

  const [outdated, setOutdated] = useState(false)
  const requests = useRef<{ active?: Promise<void>; again: boolean }>({ again: false })
  const refresh = useCallback(() => {
    const q = requests.current
    // A change saved during a poll must wait for a fresh response. Several saves share one follow-up.
    if (q.active) { q.again = true; return q.active }
    q.active = (async () => {
      try {
        do {
          q.again = false
          try {
            const [c, e, ch] = await Promise.all([api.content(), api.calendar(), api.channels()])
            if (q.again) continue
            setContent(c); setEntries(e); setChannels(ch); setReady(true); setOutdated(false)
          } catch {
            if (!q.again) setOutdated(true)
          }
        } while (q.again)
      } finally {
        q.active = undefined
      }
    })()
    return q.active
  }, [])
  useEffect(() => {
    const poll = () => { if (!document.hidden && !requests.current.active) void refresh() }
    const resume = () => { if (!document.hidden) void refresh() }
    poll()
    const t = window.setInterval(poll, 20_000)
    document.addEventListener('visibilitychange', resume)
    window.addEventListener('online', resume)
    return () => {
      window.clearInterval(t)
      document.removeEventListener('visibilitychange', resume)
      window.removeEventListener('online', resume)
    }
  }, [refresh])

  const working = useRef({ content, entries }); working.current = { content, entries }
  const go = useCallback((to: Tab, opened?: Store['open']) => {
    let t = to, o = opened
    const moved = MOVED[t]
    if (moved) { t = moved[0]; o = { ...moved[1], ...o } }
    // A live service has one page: links to its calendar entry or its post sheet open that page instead.
    const { content: cs, entries: es } = working.current
    const live = (t === 'services' || t === 'calendar') && o?.entry ? es.find((e) => e.id === o!.entry && e.live) : undefined
    if (live) { t = 'service'; o = { content: live.content_id, svc: ['published', 'partial', 'failed'].includes(live.status) ? 'golive' : 'overview' } }
    else if (t === 'content' && o?.content && cs.some((c) => c.id === o!.content && c.kind === 'broadcast' && !!c.media_id)) { t = 'service'; o = { content: o.content } }
    const next: Route = { tab: t, open: o ?? null }
    const same = shown.current.tab === t && !o && !shown.current.open
    if (!same) pushRoute(next)
    show(t, o ?? null)
  }, [show])

  useEffect(() => onRoute((e) => {
    const here = shown.current
    if ('guard' in e) {
      if (exiting.current) {  // the person said Leave: step off the guard too, or tell them how to finish on a phone
        exiting.current = false
        back()
        window.setTimeout(() => { if (!document.hidden) { try { window.close() } catch { /* not ours to close */ } toast('Press back once more to close urPost') } }, 500)
        return
      }
      pushRoute(here)  // stay on this page; the guard stays underneath
      setPrompt('exit')
      return
    }
    if (promptRef.current) { pushRoute(here); return }  // a question is open: Back again changes nothing
    if (hasUnsaved() && !discard.current) { pushRoute(here); setPrompt('unsaved'); return }
    discard.current = false
    show(e.route.tab as Tab, e.route.open as Store['open'])
  }), [show, toast])

  // Google and Facebook send the person back here with the outcome in the address; show it once and clear it.
  useEffect(() => {
    const q = new URLSearchParams(window.location.search)
    if (q.has('billing')) {
      window.history.replaceState(window.history.state, '', window.location.pathname)
      go('pilot')
      if (q.get('billing') === 'return') toast('Refresh after Stripe confirms your status.')
      return
    }
    const connected = q.get('connected'), error = q.get('error'), fbpick = q.get('fbpick'), entry = Number(q.get('entry'))
    if (!connected && !error && !fbpick && !entry) return
    window.history.replaceState(window.history.state, '', window.location.pathname)
    if (entry) { go('services', { entry }); return }  // an alert's link opens what it is about
    go('channels')
    if (connected) toast(`${connected} connected`)
    if (error) toast(error, 'bad')
    if (fbpick) setPick(fbpick)
    void refresh()
  }, [toast, refresh, go])

  const known = SPACES.some((sp) => sp.pages.includes(tab)) && (!PAGE_PERM[tab] || can(me, PAGE_PERM[tab]!))
  const active: Tab = known ? tab : 'today'
  const lit = SPACES.find((sp) => sp.pages.includes(active))!.id
  useEffect(() => { try { localStorage.setItem('tab', active) } catch { /* optional */ } }, [active])
  useEffect(() => {  // a new page starts at its top, and the browser tab says where you are
    document.getElementById('main')?.scrollTo({ top: 0 })
    document.title = `${TITLES[active] ?? 'urPost'} · ${me.org.name}`
  }, [active, me.org.name])

  const needsYou = useMemo(() => {
    const canApprove = can(me, 'content.approve')
    const approvals = canApprove ? content.filter((c) => !c.archived_at && !c.revisions[c.revisions.length - 1].approved).length : 0
    const problems = entries.filter((e) => needsPerson(e, Date.now())).length
    const logins = can(me, 'channels.manage') ? channels.filter((c) => c.status === 'error').length : 0
    return approvals + problems + logins
  }, [me, content, entries, channels])

  const store: Store = {
    me, content, entries, channels, ready, refresh, reloadMe, open,
    go,
    clearOpen: () => { shown.current = { tab: shown.current.tab, open: null }; replaceRoute(shown.current); setOpen(null) },
  }
  const who = me.name || me.email

  return (
    <StoreCtx.Provider value={store}>
      <div className="app">
        <header className="topbar">
          <DemoTools />
          <OrgMark logoId={(me.org.appearance ?? DEFAULT_ORG).logo_media_id} name={me.org.name} />
          <span className="org"><strong className="clip">{me.org.name}</strong><span>{roleLabel(me.role)}</span></span>
          <button className="icon-btn search-key" aria-label="Ask urPost" title="Ask urPost (Ctrl K)" onClick={() => setAsking(true)}><Icon name="search" /><span>Ask urPost</span><kbd>Ctrl K</kbd></button>
          <button className="icon-btn" aria-label="Alerts" aria-current={active === 'alerts' ? 'page' : undefined} onClick={() => store.go('alerts')}><Icon name="bell" /></button>
          <button className="icon-btn mobile-settings" aria-label="Settings" aria-current={lit === 'settings' ? 'page' : undefined} onClick={() => go('settings')}><Icon name="settings" /></button>
          <button className="icon-btn change-light" aria-label={theme.dark ? 'Switch to light' : 'Switch to dark'} onClick={theme.toggle}><Icon name={theme.dark ? 'sun' : 'moon'} /></button>
        </header>
        <main className="main" id="main"><div className={'page page-' + active} key={active}>
          {outdated && <Notice tone="warn">{ready ? 'The schedule and posts may be out of date.' : 'The schedule and posts could not load.'} <button className="link-btn" onClick={() => void refresh()}>Refresh now</button></Notice>}
          {SPACES.find((sp) => sp.id === 'settings')!.pages.includes(active) && active !== 'settings' && (
            <button className="back" onClick={() => store.go('settings')}><Icon name="chevron" size={16} />Settings</button>
          )}
          <ScreenBoundary>
            {active === 'today' && <TodayScreen />}
            {active === 'create' && <CreateScreen />}
            {active === 'pilot' && <InstallationScreen />}
            {active === 'teaching' && <TeachingScreen />}
            {active === 'week' && <WeekScreen />}
            {active === 'insights' && <InsightsScreen />}
            {active === 'practice' && <PracticeScreen />}
            {(active === 'content' || active === 'library') && <button className="back" onClick={() => go('create')}><Icon name="chevron" size={16} />Create</button>}
            {active === 'content' && <ContentScreen />}
            {(active === 'services' || active === 'calendar') && <ServicesScreen calendar={active === 'calendar'} />}
            {active === 'settings' && <SettingsScreen />}
            {active === 'appearance' && <AppearanceScreen theme={theme} />}
            {active === 'account' && <AccountScreen onSignOut={onSignOut} />}
            {active === 'bin' && <BinScreen />}
            {active === 'library' && <StudioScreen />}
            {active === 'channels' && <ChannelsScreen />}
            {active === 'addons' && <AddOnsScreen />}
            {active === 'people' && <PeopleScreen />}
            {active === 'alerts' && <AlertsScreen />}
            {active === 'live' && <LiveRoomScreen />}
            {active === 'streambox' && <StreamboxScreen />}
            {active === 'church' && <ChurchScreen />}
            {active === 'shares' && <SharesScreen />}
            {active === 'service' && <ServicePage />}
            {active === 'presets' && <PresetsScreen />}
            {active === 'ai' && <AIProvidersScreen />}
            {active === 'health' && <HealthScreen />}
          </ScreenBoundary>
        </div></main>
        {prompt && <LeaveDialog kind={prompt} onStay={() => setPrompt(null)} onLeave={() => {
          const k = prompt
          setPrompt(null)
          if (k === 'exit') { exiting.current = true; back() } else { discard.current = true; back() }
        }} />}
        {asking && <ScreenBoundary><AskSheet onClose={() => setAsking(false)} /></ScreenBoundary>}
        {pick && <ScreenBoundary><PagePickSheet nonce={pick} onClose={() => setPick(null)} onDone={() => { setPick(null); void refresh() }} /></ScreenBoundary>}
        <nav className="nav" aria-label="Sections">
          <div className="rail-brand">
            <OrgMark size={39} logoId={(me.org.appearance ?? DEFAULT_ORG).logo_media_id} name={me.org.name} />
            <strong>{(me.org.appearance ?? DEFAULT_ORG).app_name || 'urPost'}</strong>
          </div>
          <span className="rail-caption">Workspace</span>
          {SPACES.map((t) => (
            <button className={'nav-' + t.id} key={t.id} aria-current={lit === t.id ? 'page' : undefined} onClick={() => store.go(t.id)}>
              <Icon name={t.icon} size={22} />
              <span>{t.label}</span>
              {t.id === 'today' && needsYou > 0 && <span className="badge-dot num" aria-label={`${needsYou} need you`}>{needsYou}</span>}
            </button>
          ))}
          <div className="rail-group">
            <span className="rail-caption">Shortcuts</span>
            <button data-open={active === 'content'} onClick={() => go('content')}><Icon name="content" size={21} />Posts</button>
            <button data-open={active === 'library'} onClick={() => go('library')}><Icon name="studio" size={21} />Studio</button>
            <button data-open={active === 'live'} onClick={() => go('live')}><Icon name="channels" size={21} />Control room</button>
            <button data-open={active === 'practice'} onClick={() => go('practice')}><Icon name="shield" size={21} />Rehearse</button>
          </div>
          <div className="rail-foot">
            <button className="who" aria-current={active === 'account' ? 'page' : undefined} onClick={() => store.go('account')} title="Your account">
              <Avatar name={who} /><span className="stack-s" style={{ minWidth: 0, gap: 0 }}><strong className="clip">{who}</strong><span className="faint">{roleLabel(me.role)}</span></span>
            </button>
            {!window.__URPOST_DEMO__ && <button className="rail-act" onClick={onSignOut}><Icon name="out" size={18} />Sign out</button>}
          </div>
        </nav>
      </div>
    </StoreCtx.Provider>
  )
}
