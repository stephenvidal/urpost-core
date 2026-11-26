import { lazy, Suspense, useState, type ComponentType } from 'react'
import { ApiError, api, can, type Content, type CoversUpdate } from '../api'
import { useStore } from '../store'
import { dateShort, Icon, Notice, Skeleton, timeOf, useLoad } from '../ui'
import { CoverPicker, type CoverItem } from './CoverPicker'

// The builder is supplied by the sibling phase. A missing module leaves the rest usable.
type BuilderProps = { title: string; seriesName?: string; seriesId?: number | null; seriesLook?: number | null; speaker?: string; date?: string; mediaId: number | null; onClose: () => void; onAttach: (imageId: number) => Promise<void> }
const builders = import.meta.glob<{ default: ComponentType<BuilderProps> }>('./ThumbnailBuilder.tsx')
const loader = builders['./ThumbnailBuilder.tsx']
const Builder = loader ? lazy(loader) : null
export const thumbnailBuilderAvailable = !!Builder

export function ThumbnailStudio(props: BuilderProps & { seriesId: number | null; contentId?: number }) {
  return <Suspense fallback={<div className="studio"><Skeleton rows={2} height={200} /></div>}><BuilderWithSeries {...props} /></Suspense>
}

function BuilderWithSeries({ seriesId, contentId, ...props }: BuilderProps & { seriesId: number | null; contentId?: number }) {
  const { me } = useStore()
  const series = useLoad(() => seriesId === null ? Promise.resolve([]) : api.series())
  // Auto-design fills the date from this service's next scheduled time, in the organization's zone.
  const calendar = useLoad(() => contentId === undefined ? Promise.resolve([]) : api.calendar().catch(() => []))
  if (!Builder) return null
  if ((seriesId !== null && !series.data && !series.error) || !calendar.data) return <div className="studio"><Skeleton rows={2} height={200} /></div>
  const s = series.data?.find(x => x.id === seriesId)
  const next = calendar.data.filter(e => e.content_id === contentId && e.status !== 'cancelled').sort((a, b) => a.scheduled_at.localeCompare(b.scheduled_at)).at(-1)
  const tz = me?.org.timezone ?? 'UTC'
  return <Builder {...props} seriesId={s?.id ?? null} seriesLook={s?.look_design_id ?? null} seriesName={s?.name} speaker={props.speaker ?? s?.default_speaker ?? undefined} date={props.date ?? (next ? `${dateShort(next.scheduled_at, tz)} · ${timeOf(next.scheduled_at, tz)}` : undefined)} />
}

export function CoverPanel({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const lib = useLoad(() => api.library())
  const designs = useLoad(() => api.designs())
  const settings = useLoad(() => api.thumbnailSettings())
  const [slot, setSlot] = useState<'upcoming' | 'replay' | null>(null)
  const [studio, setStudio] = useState<'upcoming' | 'replay' | null>(null)
  const [busy, setBusy] = useState(false)
  const [stale, setStale] = useState(false)
  const [error, setError] = useState('')
  const last = c.revisions[c.revisions.length - 1]
  const media = (lib.data ?? []).find(m => m.id === (last.media_id ?? c.media_id))
  const video = c.kind === 'broadcast' || !!last.media_id || (!!media && (media.kind === 'recording' || media.content_type.startsWith('video/')))
  if (!video || !lib.data) return null
  const may = can(me, 'content.write') && !c.archived_at && !stale
  const designed = (designs.data ?? []).filter(d => d.media_id)
  const items: CoverItem[] = [...designed.map(d => ({ id: d.media_id!, name: d.name })), ...lib.data.filter(m => !m.design_id && !m.offloaded && ['image/jpeg', 'image/png'].includes(m.content_type)).map(m => ({ id: m.id, name: m.title }))]
  const commit = async (change: Omit<CoversUpdate, 'expected_rev'>) => {
    setBusy(true); setError('')
    try {
      await api.setCovers(c.id, { expected_rev: last.rev, ...change })
      await refresh(); setSlot(null)
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setSlot(null)
        try { await Promise.all([refresh(), settings.reload()]); setError('This draft or workspace default changed. Review the refreshed version before choosing again; nothing was retried.') }
        catch { setStudio(null); setError('This draft changed, but refresh failed. Close and reopen it before choosing again.'); setStale(true) }
      } else setError(e instanceof Error ? e.message : String(e))
      throw e
    } finally { setBusy(false) }
  }
  const attach = (which: 'upcoming' | 'replay', id: number) => commit(which === 'replay' ? { replay_thumbnail_id: id } : { upcoming_mode: 'custom', upcoming_thumbnail_id: id })
  const source = last.upcoming_thumbnail_mode === 'inherit' ? `Workspace default · version ${last.thumbnail_default_version ?? 'unknown'}` : last.upcoming_thumbnail_mode === 'custom' ? 'Custom image' : last.upcoming_thumbnail_mode === 'leave_unchanged' ? 'No upcoming cover' : 'Legacy thumbnail'
  const card = (which: 'upcoming' | 'replay', id: number | null | undefined) => <div className="cover-card stack-s" key={which}>
    <span className="eyebrow">{which === 'replay' ? 'Replay' : c.kind === 'broadcast' ? 'Upcoming' : 'Published thumbnail'}</span>
    <div className="thumb-now">{id ? <img src={`/api/library/${id}/file`} alt={`${which} cover`} /> : <span>No image selected</span>}</div>
    <span className="faint">{which === 'replay' ? 'Draft only — replay delivery is not enabled.' : source}</span>
    {may && <div className="cluster"><button type="button" className="btn sm" disabled={busy} onClick={() => { setError(''); setSlot(which) }}>Choose image</button>
      {Builder && can(me, 'library.write') && <button type="button" className="btn sm" disabled={busy} onClick={() => { setSlot(null); setStudio(which) }}>Build thumbnail</button>}
      {id && <button type="button" className="btn sm quiet" disabled={busy} onClick={() => void commit(which === 'replay' ? { replay_thumbnail_id: null } : { upcoming_mode: 'leave_unchanged' }).catch(() => {})}>Clear</button>}
    </div>}
    {which === 'upcoming' && may && c.kind === 'broadcast' && !settings.error && settings.data?.upcoming_thumbnail_id && <div className="stack-s"><span className="faint">Current workspace default · version {settings.data.version}</span><div className="thumb-now"><img src={`/api/library/${settings.data.upcoming_thumbnail_id}/file`} alt="Current workspace default" /></div><div><button type="button" className="btn sm" disabled={busy} onClick={() => void commit({ upcoming_mode: 'inherit', thumbnail_default_version: settings.data!.version }).catch(() => {})}>Use workspace default (v{settings.data.version})</button></div></div>}
  </div>
  return <div className="thumb-panel stack-s">
    <span className="eyebrow"><Icon name="image" size={14} /> Covers</span>
    <div className="cover-columns">{card('upcoming', last.thumbnail_id)}{c.kind === 'broadcast' && card('replay', last.replay_thumbnail_id)}</div>
    {error && <Notice tone="warn">{error}</Notice>}
    {slot && <CoverPicker key={slot} items={items} canUpload={can(me, 'library.write')} onCancel={() => setSlot(null)} onUse={id => attach(slot, id)} />}
    <span className="faint">Changing a cover creates a draft revision for approval. It does not approve or schedule anything.</span>
    {studio && Builder && <Suspense fallback={<div className="studio"><Skeleton rows={2} height={200} /></div>}><BuilderWithSeries key={`${c.id}:${c.series_id}:${studio}`} title={c.title} seriesId={c.series_id} mediaId={last.media_id ?? c.media_id} onClose={() => { setStudio(null); void lib.reload(); void designs.reload() }} onAttach={id => attach(studio, id)} /></Suspense>}
  </div>
}
