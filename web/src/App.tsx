import { useCallback, useEffect, useState } from 'react'
import { api, ApiError, type Me, can } from './api'
import { Auth } from './screens/Auth'
import { ContentScreen } from './screens/Content'
import { LibraryScreen } from './screens/Library'
import { CalendarScreen } from './screens/Calendar'
import { PeopleScreen } from './screens/People'
import { ChannelsScreen } from './screens/Channels'

type Tab = 'content' | 'calendar' | 'library' | 'channels' | 'people'
const TABS: { id: Tab; label: string }[] = [
  { id: 'content', label: 'Content' },
  { id: 'calendar', label: 'Calendar' },
  { id: 'library', label: 'Library' },
  { id: 'channels', label: 'Channels' },
  { id: 'people', label: 'People' },
]

export function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined)
  const [needsSetup, setNeedsSetup] = useState(false)
  const [tab, setTab] = useState<Tab>(() => {
    try {
      return (localStorage.getItem('tab') as Tab) || 'content'
    } catch {
      return 'content'
    }
  })

  const load = useCallback(async () => {
    try {
      setMe(await api.me())
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) {
        setNeedsSetup((await api.setupStatus()).needs_setup)
        setMe(null)
      } else throw e
    }
  }, [])
  useEffect(() => {
    void load()
  }, [load])
  useEffect(() => {
    try {
      localStorage.setItem('tab', tab)
    } catch {
      /* storage may be unavailable */
    }
  }, [tab])

  if (me === undefined) return <p className="center muted">Loading…</p>
  if (me === null) return <Auth onDone={load} needsSetup={needsSetup} setNeedsSetup={setNeedsSetup} />

  const tabs = TABS.filter((t) => (t.id !== 'people' || can(me, 'people.manage')) && (t.id !== 'channels' || can(me, 'channels.manage')))
  const active = tabs.some((t) => t.id === tab) ? tab : 'content'
  return (
    <>
      <header className="top">
        <strong>{me.org.name}</strong>
        <span>
          <span className="muted" style={{ color: '#ffffffaa', marginRight: 8 }}>{me.role}</span>
          <button onClick={async () => { await api.logout(); setMe(null) }}>Sign out</button>
        </span>
      </header>
      <main>
        {active === 'content' && <ContentScreen me={me} />}
        {active === 'calendar' && <CalendarScreen me={me} />}
        {active === 'library' && <LibraryScreen me={me} />}
        {active === 'channels' && <ChannelsScreen me={me} />}
        {active === 'people' && <PeopleScreen me={me} />}
      </main>
      <nav className="tabs" aria-label="Sections">
        {tabs.map((t) => (
          <button key={t.id} aria-current={active === t.id ? 'page' : undefined} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </nav>
    </>
  )
}
