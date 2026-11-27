import { type ReactNode, useMemo, useState } from 'react'
import { ApiError, api, type DesignRow, type Media } from '../api'
import { bytes, dateShort, Icon, type IconName, Notice, useToast } from '../ui'
import { formatsOf, isTranscriptFile, type TranscriptSet, transcriptTitle } from './TranscriptSheet'

/** The file manager: everything in the Library and every saved design, grouped by type, each group sortable. */

export type GroupId = 'video' | 'audio' | 'pictures' | 'generated' | 'designs' | 'clips' | 'text' | 'other'

export const GROUPS: { id: GroupId; label: string; one: string; icon: IconName }[] = [
  { id: 'video', label: 'Recordings and video', one: 'Video', icon: 'video' },
  { id: 'audio', label: 'Audio', one: 'Audio', icon: 'mic' },
  { id: 'pictures', label: 'Pictures', one: 'Picture', icon: 'image' },
  { id: 'generated', label: 'Generated pictures', one: 'Generated', icon: 'spark' },
  { id: 'designs', label: 'Designs and thumbnails', one: 'Design', icon: 'brush' },
  { id: 'clips', label: 'Clips', one: 'Clip', icon: 'video' },
  { id: 'text', label: 'Transcripts', one: 'Transcript', icon: 'text' },
  { id: 'other', label: 'Other files', one: 'File', icon: 'file' },
]

type SortId = 'new' | 'old' | 'az' | 'za' | 'big' | 'small'
const SORTS: { id: SortId; label: string; sized?: boolean }[] = [
  { id: 'new', label: 'Newest' }, { id: 'old', label: 'Oldest' },
  { id: 'az', label: 'A to Z' }, { id: 'za', label: 'Z to A' },
  { id: 'big', label: 'Largest', sized: true }, { id: 'small', label: 'Smallest', sized: true },
]

const ext = (f: string) => f.toLowerCase().split('.').pop() ?? ''

/** Which group a library file belongs to. Some uploads arrive as application/octet-stream, so the extension is the fallback. */
export function classify(m: Media): GroupId {
  const t = m.content_type
  if (m.kind === 'clip') return 'clips'
  if (isTranscriptFile(m)) return 'text'
  if (t.startsWith('image/')) return m.generated ? 'generated' : 'pictures'
  if (t.startsWith('audio/') || ['mp3', 'm4a', 'wav', 'ogg', 'aac', 'flac'].includes(ext(m.filename))) return 'audio'
  if (t.startsWith('video/') || m.kind === 'recording' || ['mp4', 'm4v', 'mov', 'webm', 'mkv'].includes(ext(m.filename))) return 'video'
  if (['vtt', 'srt', 'txt'].includes(ext(m.filename))) return 'text'
  return 'other'
}

type Item = {
  key: string; group: GroupId; title: string; size: number; when: string
  media?: Media; design?: DesignRow; transcript?: TranscriptSet; sub: string
}

type Props = {
  media: Media[]
  designs: DesignRow[]
  tz: string
  canDelete: boolean
  onOpenMedia: (m: Media) => void
  onOpenDesign: (d: DesignRow) => void
  onOpenTranscript: (t: TranscriptSet) => void
  onChanged: () => Promise<void>
  /** Extra markers for a file's tile (a transcript status, for instance). */
  badge?: (m: Media) => ReactNode
}

const store = {
  get: (k: string, d: string) => { try { return localStorage.getItem(k) ?? d } catch { return d } },
  set: (k: string, v: string) => { try { localStorage.setItem(k, v) } catch { /* private window */ } },
}

const sortItems = (items: Item[], s: SortId) => {
  const by: Record<SortId, (a: Item, b: Item) => number> = {
    new: (a, b) => Date.parse(b.when) - Date.parse(a.when),
    old: (a, b) => Date.parse(a.when) - Date.parse(b.when),
    az: (a, b) => a.title.localeCompare(b.title, undefined, { numeric: true, sensitivity: 'base' }),
    za: (a, b) => b.title.localeCompare(a.title, undefined, { numeric: true, sensitivity: 'base' }),
    big: (a, b) => b.size - a.size,
    small: (a, b) => a.size - b.size,
  }
  return [...items].sort(by[s])
}

const PREVIEW = 8

export function FileManager({ media, designs, tz, canDelete, onOpenMedia, onOpenDesign, onOpenTranscript, onChanged, badge }: Props) {
  const toast = useToast()
  const [q, setQ] = useState('')
  const [only, setOnly] = useState<GroupId | 'all'>('all')
  const [view, setView] = useState<'grid' | 'list'>(() => (store.get('fm.view', 'grid') === 'list' ? 'list' : 'grid'))
  const [sorts, setSorts] = useState<Record<string, SortId>>(() => { try { return JSON.parse(store.get('fm.sorts', '{}')) } catch { return {} } })
  const [open, setOpen] = useState<Set<GroupId>>(new Set())  // groups expanded past their first few
  const [folded, setFolded] = useState<Set<GroupId>>(new Set())
  const [selecting, setSelecting] = useState(false)
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [confirm, setConfirm] = useState(false)
  const [working, setWorking] = useState(false)
  const [refused, setRefused] = useState<string[]>([])

  const all = useMemo<Item[]>(() => {
    const ids = new Set(media.map((m) => m.id))
    // A recording's transcript files (timed lines, SRT, VTT) are one item: people pick the format when they download.
    const sets = new Map<number, TranscriptSet>()
    for (const m of media) {
      if (!isTranscriptFile(m) || m.design_id) continue
      const pid = m.parent_id as number
      const set = sets.get(pid) ?? { parentId: pid, recording: media.find((r) => r.id === pid) ?? null, files: [] }
      set.files.push(m); sets.set(pid, set)
    }
    const texts: Item[] = [...sets.values()].map((t) => {
      const size = t.files.reduce((a, f) => a + f.size, 0)
      const when = t.files.reduce((a, f) => (f.created_at > a ? f.created_at : a), t.files[0].created_at)
      const fmts = formatsOf(t).map((f) => f.label).join(' · ')
      return { key: `t${t.parentId}`, group: 'text', title: transcriptTitle(t), size, when, transcript: t, sub: `${fmts || 'Captions'} · ${dateShort(when, tz)}` }
    })
    const files: Item[] = media
      // A design's own picture shows with its design; add-on pictures (poster frames) stay inside their recording.
      .filter((m) => !m.design_id && !isTranscriptFile(m) && (m.parent_id === null || !ids.has(m.parent_id) || classify(m) === 'clips'))
      .map((m) => ({ key: `m${m.id}`, group: classify(m), title: m.title, size: m.size, when: m.created_at, media: m,
        sub: `${bytes(m.size)} · ${dateShort(m.created_at, tz)}${m.offloaded ? ' · On the NAS' : ''}` }))
    const ds: Item[] = designs.map((d) => ({ key: `d${d.id}`, group: 'designs', title: d.name, size: 0, when: d.updated_at, design: d,
      sub: `${d.width} × ${d.height} · ${dateShort(d.updated_at, tz)}` }))
    return [...files, ...texts, ...ds]
  }, [media, designs, tz])

  const needle = q.trim().toLowerCase()
  const shown = useMemo(() => all.filter((i) => !needle || i.title.toLowerCase().includes(needle) || (i.transcript && ('transcript captions srt vtt subtitles ' + i.transcript.files.map((f) => f.filename).join(' ')).includes(needle)) || i.media?.filename.toLowerCase().includes(needle) || (i.media?.alt ?? '').toLowerCase().includes(needle)), [all, needle])
  const counts = useMemo(() => { const c: Partial<Record<GroupId, number>> = {}; for (const i of shown) c[i.group] = (c[i.group] ?? 0) + 1; return c }, [shown])
  const groups = GROUPS.filter((g) => (counts[g.id] ?? 0) > 0 && (only === 'all' || only === g.id))
  const present = GROUPS.filter((g) => all.some((i) => i.group === g.id))

  const sortOf = (g: GroupId): SortId => sorts[g] ?? 'new'
  const setSort = (g: GroupId, s: SortId) => setSorts((cur) => { const n = { ...cur, [g]: s }; store.set('fm.sorts', JSON.stringify(n)); return n })
  const setViewMode = (v: 'grid' | 'list') => { setView(v); store.set('fm.view', v) }

  const toggle = (k: string) => setPicked((s) => { const n = new Set(s); if (n.has(k)) n.delete(k); else n.add(k); return n })
  const stopSelecting = () => { setSelecting(false); setPicked(new Set()); setConfirm(false); setRefused([]) }
  const visibleKeys = groups.flatMap((g) => shown.filter((i) => i.group === g.id).map((i) => i.key))
  const clickItem = (i: Item) => { if (selecting) toggle(i.key); else if (i.transcript) onOpenTranscript(i.transcript); else if (i.media) onOpenMedia(i.media); else if (i.design) onOpenDesign(i.design) }

  const removeSelected = async () => {
    setWorking(true); setConfirm(false)
    const refusedNow: string[] = []; const left = new Set<string>(); let done = 0
    for (const i of all.filter((x) => picked.has(x.key))) {
      try {
        if (i.transcript) { for (const f of i.transcript.files) await api.deleteMedia(f.id) } else if (i.media) await api.deleteMedia(i.media.id); else if (i.design) await api.deleteDesign(i.design.id)
        done++
      } catch (e) {
        left.add(i.key)
        const why = e instanceof ApiError && e.blockers.length ? e.blockers.map((b) => b.text).join('; ') : e instanceof Error ? e.message : String(e)
        refusedNow.push(`${i.title}: ${why}`)
      }
    }
    setWorking(false); setPicked(left); setRefused(refusedNow)
    if (done) toast(`Deleted ${done} ${done === 1 ? 'file' : 'files'}`)
    if (!left.size) setSelecting(false)
    await onChanged()
  }

  return (
    <div className="fm">
      <div className="fm-tools">
        <label className="fm-search">
          <Icon name="search" size={18} />
          <input className="input" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search names" aria-label="Search files and designs" />
        </label>
        <div className="fm-actions">
          <div className="seg" role="group" aria-label="View">
            <button aria-pressed={view === 'grid'} onClick={() => setViewMode('grid')} aria-label="Grid view" title="Grid"><Icon name="square" size={16} /></button>
            <button aria-pressed={view === 'list'} onClick={() => setViewMode('list')} aria-label="List view" title="List"><Icon name="alignl" size={16} /></button>
          </div>
          {canDelete && <button className={`btn sm ${selecting ? 'primary' : ''}`} onClick={() => (selecting ? stopSelecting() : setSelecting(true))}>{selecting ? 'Done' : 'Select'}</button>}
        </div>
      </div>

      <div className="fm-chips" role="group" aria-label="Show">
        <button className="fm-chip" aria-pressed={only === 'all'} onClick={() => setOnly('all')}>All <span className="num">{shown.length}</span></button>
        {present.map((g) => (
          <button key={g.id} className="fm-chip" aria-pressed={only === g.id} onClick={() => setOnly(only === g.id ? 'all' : g.id)}>
            <Icon name={g.icon} size={15} />{g.one} <span className="num">{counts[g.id] ?? 0}</span>
          </button>
        ))}
      </div>

      {selecting && (
        <div className="fm-bar" role="region" aria-label="Selected files">
          <span><strong className="num">{picked.size}</strong> selected</span>
          <span className="cluster">
            <button className="btn sm quiet" onClick={() => setPicked(picked.size >= visibleKeys.length ? new Set() : new Set(visibleKeys))}>{picked.size >= visibleKeys.length && picked.size > 0 ? 'Clear' : 'Select all shown'}</button>
            {confirm
              ? <><button className="btn sm danger" disabled={working} onClick={() => void removeSelected()}>Yes, delete {picked.size}</button><button className="btn sm" onClick={() => setConfirm(false)}>Keep</button></>
              : <button className="btn sm danger" disabled={working || picked.size === 0} onClick={() => setConfirm(true)}><Icon name="trash" size={16} />{working ? 'Deleting…' : 'Delete'}</button>}
          </span>
        </div>
      )}
      {refused.length > 0 && (
        <Notice tone="warn">
          <strong>{refused.length === 1 ? 'One was' : `${refused.length} were`} not deleted.</strong>
          <ul className="fm-refused">{refused.map((r, i) => <li key={i}>{r}</li>)}</ul>
        </Notice>
      )}

      {groups.length === 0 && <p className="muted fm-none">{needle ? `Nothing matches “${q.trim()}”.` : 'Nothing here yet.'}</p>}

      {groups.map((g) => {
        const sort = sortOf(g.id)
        const rows = sortItems(shown.filter((i) => i.group === g.id), sort)
        const solo = only !== 'all'
        const expanded = solo || open.has(g.id)
        const list = folded.has(g.id) ? [] : expanded ? rows : rows.slice(0, PREVIEW)
        const sized = g.id !== 'designs'
        return (
          <section key={g.id} className="fm-group" aria-label={g.label}>
            <header className="fm-head">
              <button className="fm-fold" aria-expanded={!folded.has(g.id)} onClick={() => setFolded((s) => { const n = new Set(s); if (n.has(g.id)) n.delete(g.id); else n.add(g.id); return n })}>
                <span className="glyph"><Icon name={g.icon} size={18} /></span>
                <h2>{g.label}</h2><span className="count num">{rows.length}</span>
              </button>
              <label className="fm-sort"><span className="sr-only">Sort {g.label}</span>
                <select className="select" value={sort} onChange={(e) => setSort(g.id, e.target.value as SortId)}>
                  {SORTS.filter((s) => sized || !s.sized).map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                </select>
              </label>
            </header>
            {view === 'grid' ? (
              <div className="grid fm-grid">{list.map((i) => <Card key={i.key} i={i} picking={selecting} on={picked.has(i.key)} onClick={() => clickItem(i)} badge={i.media && badge?.(i.media)} />)}</div>
            ) : (
              <div className="list">{list.map((i) => <RowItem key={i.key} i={i} picking={selecting} on={picked.has(i.key)} onClick={() => clickItem(i)} badge={i.media && badge?.(i.media)} />)}</div>
            )}
            {!solo && !folded.has(g.id) && rows.length > PREVIEW && (
              <button className="btn sm quiet fm-more" onClick={() => setOpen((s) => { const n = new Set(s); if (n.has(g.id)) n.delete(g.id); else n.add(g.id); return n })}>
                {expanded ? 'Show fewer' : `Show all ${rows.length}`}
              </button>
            )}
          </section>
        )
      })}
    </div>
  )
}

function Thumb({ i }: { i: Item }) {
  const g = GROUPS.find((x) => x.id === i.group)!
  const m = i.media
  if (m && m.content_type.startsWith('image/')) return <img src={`/api/library/${m.id}/file`} alt={m.alt ?? ''} loading="lazy" />
  if (i.design?.media_id) return <img src={`/api/library/${i.design.media_id}/file?v=${i.design.version}`} alt="" loading="lazy" />
  return <Icon name={g.icon} size={32} />
}

function Check({ on }: { on: boolean }) {
  return <span className={`fm-check ${on ? 'on' : ''}`} aria-hidden="true">{on && <Icon name="check" size={14} stroke={3} />}</span>
}

function Card({ i, picking, on, onClick, badge }: { i: Item; picking: boolean; on: boolean; onClick: () => void; badge?: ReactNode }) {
  return (
    <button className={`tile fm-tile ${on ? 'picked' : ''}`} onClick={onClick} aria-pressed={picking ? on : undefined}>
      <span className={`thumb ${i.group === 'designs' ? 'wide' : ''} g-${i.group}`}><Thumb i={i} />
        {i.media?.generated && <span className="gen-tag">Generated</span>}
        {picking && <Check on={on} />}
      </span>
      <span className="meta"><span className="row-title clip">{i.title}</span><span className="faint">{i.sub}</span>{badge}</span>
    </button>
  )
}

function RowItem({ i, picking, on, onClick, badge }: { i: Item; picking: boolean; on: boolean; onClick: () => void; badge?: ReactNode }) {
  return (
    <button className={`row fm-row ${on ? 'picked' : ''}`} onClick={onClick} aria-pressed={picking ? on : undefined}>
      {picking && <Check on={on} />}
      <span className={`fm-mini g-${i.group}`}><Thumb i={i} /></span>
      <span className="row-main"><span className="row-title clip">{i.title}</span><span className="faint">{i.sub}</span></span>
      {badge}
    </button>
  )
}
