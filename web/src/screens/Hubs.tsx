import { useEffect, useState, type ReactNode } from 'react'
import { api, can } from '../api'
import { useStore } from '../store'
import { Embedded, Empty, Glyph, Icon, PageHead, Pill, Skeleton, Tabs, useLoad } from '../ui'
import { AskAiScreen } from './AskAi'
import { PicturesScreen } from './Pictures'
import { LimitsScreen } from './Limits'
import { StorageScreen } from './Storage'
import { BackupsScreen } from './Backups'
import { CutoverScreen } from './Cutover'
import { IntroClosingScreen } from './IntroClosing'
import { BlackoutsScreen } from './Blackouts'
import { CinematicScreen } from './Cinematic'

/** A Settings page made of parts: one title, one tab bar, and each part's own screen under it (without its own title).
 *  The part shown is kept per browser, and a link can open a given part (`open.sub`). */
type Part = { id: string; label: string; perm?: string; body: () => ReactNode }
function PartsPage({ id, title, lede, parts }: { id: string; title: string; lede: string; parts: Part[] }) {
  const { me, open, clearOpen } = useStore()
  const mine = parts.filter((p) => !p.perm || can(me, p.perm))
  const key = `parts:${id}`
  const [tab, setTab] = useState(() => {
    let t = ''
    try { t = localStorage.getItem(key) ?? '' } catch { /* optional */ }
    return mine.some((p) => p.id === t) ? t : mine[0]?.id ?? ''
  })
  useEffect(() => { if (open?.sub && mine.some((p) => p.id === open.sub)) { setTab(open.sub); clearOpen() } }, [open, clearOpen])  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { try { localStorage.setItem(key, tab) } catch { /* optional */ } }, [key, tab])
  const cur = mine.find((p) => p.id === tab) ?? mine[0]
  return (
    <>
      <PageHead title={title} lede={lede} help={`${id}.${cur?.id ?? ''}`} />
      {mine.length > 1 && <Tabs label={title} tabs={mine.map((p) => ({ id: p.id, label: p.label }))} value={cur?.id ?? ''} onChange={setTab} />}
      {cur ? <Embedded><div className="parts-body" key={cur.id}>{cur.body()}</div></Embedded> : <Empty icon="shield" title="Nothing here for your role">An owner or admin looks after these settings.</Empty>}
    </>
  )
}

/** Settings › Service presets: how a kind of service is made. Today these are the church-wide intro and closing, the
 *  blackout looks, the cinematic study and each schedule's post plan; named presets per schedule come with the Service
 *  model (Phase 2). Nothing here changes a service that is already approved. */
export function PresetsScreen() {
  return <PartsPage id="presets" title="Service presets" lede="How each kind of service is usually made. A schedule uses them, and every service can still change its own." parts={[
    { id: 'kinds', label: 'Schedules', body: () => <PresetKinds /> },
    { id: 'program', label: 'Intro and closing', perm: 'library.settings', body: () => <IntroClosingScreen /> },
    { id: 'blackouts', label: 'Blackouts', perm: 'library.settings', body: () => <BlackoutsScreen /> },
    { id: 'cinematic', label: 'Cinematic study', perm: 'library.settings', body: () => <CinematicScreen /> },
  ]} />
}

const KIND_LABEL: Record<string, string> = { service: 'Service', study: 'Study', special: 'Special' }
const CADENCE: Record<string, string> = { off: 'Not from the streambox', week1: 'Streambox recording airs a week later', week2: 'Streambox recording airs two weeks later', week3: 'Streambox recording airs three weeks later', hold: 'Streambox recording waits for a person' }
const DAY = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

/** Each schedule and what it is set to make: kind, streambox cadence, privacy, channels and its post plan. */
function PresetKinds() {
  const { me, go, channels } = useStore()
  const list = useLoad(() => api.series())
  const live = (list.data ?? [])
  return (
    <div className="stack">
      {!list.data ? <Skeleton rows={3} /> : live.length === 0 ? (
        <Empty icon="calendar" title="No schedules yet" action={can(me, 'schedule.edit') ? <button className="btn primary" onClick={() => go('services', { view: 'schedules' })}><Icon name="plus" size={18} />Add a schedule</button> : undefined}>
          A schedule makes each week's date. Its kind (service, study or special) decides which of these presets it uses.
        </Empty>
      ) : (
        <div className="list">
          {live.map((s) => (
            <button key={s.id} className="row" onClick={() => go('services', { view: 'schedules' })}>
              <Glyph name="calendar" tone={s.active ? 'ok' : ''} />
              <span className="row-main">
                <span className="row-title">{s.name}</span>
                <span className="faint">{KIND_LABEL[s.kind ?? 'service'] ?? 'Service'} · {s.one_date ? 'one date' : `${DAY[s.weekday] ?? ''} ${s.time}`} · {s.privacy === 'public' ? 'Public' : s.privacy === 'unlisted' ? 'Unlisted' : 'Private'}</span>
                <span className="faint">{CADENCE[s.recording_cadence ?? 'off'] ?? ''}{s.post_plan?.enabled && s.post_plan.lines.length ? ` · ${s.post_plan.lines.length} posts after it airs` : ' · no posts planned'}</span>
                <span className="faint">{s.destinations.map((id) => channels.find((c) => c.id === id)?.name).filter(Boolean).join(', ') || 'No channels yet'}</span>
              </span>
              {!s.active ? <Pill>Paused</Pill> : <span className="chev"><Icon name="chevron" size={20} /></span>}
            </button>
          ))}
        </div>
      )}
      <p className="faint">Intro and closing, blackout looks and the cinematic study are shared by every schedule today. A separate set per schedule comes next.</p>
    </div>
  )
}

/** Settings › AI providers: the writing key (used by Ask urPost, writing posts, AI drafts, transcript check and the
 *  cinematic study unless an add-on has its own) and the picture key, each with its monthly limit. */
export function AIProvidersScreen() {
  return <PartsPage id="ai" title="AI providers" lede="Set keys and monthly limits for writing and pictures. Check Add-ons for tools that use their own keys." parts={[
    { id: 'writing', label: 'Writing', perm: 'library.settings', body: () => <AskAiScreen /> },
    { id: 'pictures', label: 'Pictures', perm: 'library.settings', body: () => <PicturesScreen /> },
  ]} />
}

/** Settings › Storage and health: is every part working, how full is everything, where files live, backups. */
export function HealthScreen() {
  return <PartsPage id="health" title="Storage and health" lede="Whether every part is working, how full everything is, where recordings live, and the backups." parts={[
    { id: 'status', label: 'Status and limits', perm: 'limits.read', body: () => <LimitsScreen /> },
    { id: 'storage', label: 'Storage', perm: 'limits.read', body: () => <StorageScreen /> },
    { id: 'backups', label: 'Backups', perm: 'library.settings', body: () => <BackupsScreen /> },
    { id: 'ready', label: 'Ready to go live', perm: 'channels.manage', body: () => <CutoverScreen /> },
  ]} />
}
