import { createPortal } from 'react-dom'
import { lazy, useEffect, useRef, useState } from 'react'
import { aiOf, ApiError, api, type Blocker, can, type DesignRow, getTranscript, type Job, type Media, type Transcript } from '../api'
import { nextService, STAGE_LABEL, STAGE_TONE, stageOf, useStore } from '../store'
import { useUnsaved } from '../nav'
import { bytes, dateShort, Empty, Field, Glyph, Icon, Notice, BackLayer, Pill, Section, Sheet, Skeleton, useDo, useLoad, useToast, type IconName } from '../ui'
import { eta, gb, sendFile, type Progress, type UploadLimits } from '../upload'
import { FileManager } from './FileManager'
import { UsePanel } from './UseFile'
import { FormatPicker, TranscriptSheet, type TranscriptSet } from './TranscriptSheet'
import { ShareButton } from './Share'

type Sending = { key: number; name: string; size: number; kind: string; file?: File; state: 'waiting' | 'sending' | 'done' | 'failed'; p?: Progress; error?: string; ctrl?: AbortController }
let nextKey = 1

export const Designer = lazy(() => import('./Designer'))

const iconFor = (k: string, t: string): IconName => (t.startsWith('image/') ? 'image' : t.startsWith('audio/') ? 'mic' : k === 'recording' || t.startsWith('video/') ? 'video' : 'file')

/** What a browser can show for this file. Some uploads arrive as application/octet-stream, so the extension is the fallback. */
function playKind(m: Media): 'image' | 'video' | 'audio' | null {
  const t = m.content_type
  if (t.startsWith('image/')) return 'image'
  if (t.startsWith('video/')) return 'video'
  if (t.startsWith('audio/')) return 'audio'
  const ext = m.filename.toLowerCase().split('.').pop() ?? ''
  if (['mp4', 'm4v', 'mov', 'webm'].includes(ext)) return 'video'
  if (['mp3', 'm4a', 'wav', 'ogg', 'aac', 'flac'].includes(ext)) return 'audio'
  return null
}

/** Shows the file itself in the sheet: pictures (tap to enlarge), video and audio with the browser's own player. */
function Preview({ m }: { m: Media }) {
  const kind = playKind(m)
  const src = `/api/library/${m.id}/file?inline=true`
  const [big, setBig] = useState(false)
  const [failed, setFailed] = useState(false)
  useEffect(() => { setFailed(false); setBig(false) }, [m.id])
  useEffect(() => {
    if (!big) return
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.stopPropagation(); setBig(false) } }
    window.addEventListener('keydown', key, true)  // capture, so Escape closes the picture and not the sheet behind it
    return () => window.removeEventListener('keydown', key, true)
  }, [big])
  if (!kind) return null
  if (failed) return <div className="preview-note"><Icon name={iconFor(m.kind, m.content_type)} size={22} /><span>This browser can't play this file. Download it to open it on your device.</span></div>
  if (kind === 'image') return (
    <>
      <button className="preview-image" onClick={() => setBig(true)} aria-label="View larger">
        <img src={src} alt={m.title} onError={() => setFailed(true)} />
      </button>
      {big && (
        <div className="lightbox" role="dialog" aria-modal="true" aria-label={m.title}>
          <BackLayer onBack={() => setBig(false)} />
          <button className="scrim" aria-label="Close picture" onClick={() => setBig(false)} />
          <img src={src} alt={m.title} />
          <button className="icon-btn close" aria-label="Close picture" onClick={() => setBig(false)}><Icon name="x" /></button>
        </div>
      )}
    </>
  )
  if (kind === 'video') return <video className="preview-video" src={src} controls playsInline preload="metadata" onError={() => setFailed(true)} />
  return (
    <div className="preview-audio">
      <span className="glyph gold"><Icon name="mic" size={20} /></span>
      <audio src={src} controls preload="metadata" onError={() => setFailed(true)} />
    </div>
  )
}

export function LibraryScreen() {
  const { me, go } = useStore()
  const [blockers, setBlockers] = useState<Blocker[]>([])
  const lib = useLoad(() => api.library())
  const { busy } = useDo()
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const jobs = useLoad(() => api.jobs().catch(() => [] as Job[]))  // only people who queue work can see jobs
  const kinds = useLoad(() => api.jobKinds().catch(() => [] as string[]))
  const [sel, setSel] = useState<Media | null>(null)
  const [tx, setTx] = useState<TranscriptSet | null>(null)
  const [confirm, setConfirm] = useState(false)
  const tz = me.org.timezone
  const { refresh } = useStore()
  const toast = useToast()
  const limits = useLoad(() => api.uploadLimits())
  const [queue, setQueue] = useState<Sending[]>([])
  const [make, setMake] = useState(false)
  const [limitOpen, setLimitOpen] = useState(false)
  const sendingNow = useRef(false)

  // While this recording's transcript or drafts are being made, keep its sheet up to date.
  const working = !!sel && (jobs.data ?? []).some((j) => j.subject.media_id === sel.id && (j.status === 'queued' || j.status === 'leased'))
  useEffect(() => {
    if (!working) return
    const t = window.setInterval(() => { void jobs.reload(); void lib.reload(); void refresh() }, 5000)
    return () => window.clearInterval(t)
  }, [working])  // eslint-disable-line react-hooks/exhaustive-deps

  const patch = (key: number, p: Partial<Sending>) => setQueue((q) => q.map((s) => (s.key === key ? { ...s, ...p } : s)))

  // Files go up one at a time, in pieces, with their progress on screen. One over the limit is refused here,
  // before a single byte is sent.
  const upload = (files: FileList | null) => {
    if (!files?.length) return
    const limitMb = limits.data?.upload_limit_mb
    const added: Sending[] = Array.from(files).map((file) => {
      const kind = file.type.startsWith('video/') || file.type.startsWith('audio/') || ['mkv', 'mov', 'ts', 'mpg', 'mpeg', 'm4v', 'mp3', 'm4a', 'wav', 'flac', 'ogg', 'aac'].includes(file.name.toLowerCase().split('.').pop() ?? '') ? 'recording' : file.type.startsWith('image/') ? 'image' : 'file'
      const over = limitMb && file.size > limitMb * 2 ** 20
      return { key: nextKey++, name: file.name, size: file.size, kind, file, state: over ? 'failed' : 'waiting',
        error: over ? `This file is ${bytes(file.size)}; the largest file allowed is ${gb(limitMb)}.${can(me, 'library.settings') ? ' Change limit raises it.' : ' An owner or admin can raise it.'}` : undefined }
    })
    if (input.current) input.current.value = ''
    setQueue((q) => [...q.filter((s) => s.state !== 'done'), ...added])
  }

  useEffect(() => {
    if (sendingNow.current) return
    const next = queue.find((s) => s.state === 'waiting')
    if (!next?.file) return
    sendingNow.current = true
    const ctrl = new AbortController()
    patch(next.key, { state: 'sending', ctrl, p: { sent: 0, total: next.size, rate: 0 } })
    void sendFile(next.file, next.kind, (p) => patch(next.key, { p }), ctrl.signal)
      .then(async () => {
        patch(next.key, { state: 'done', file: undefined, ctrl: undefined })
        toast(`Added ${next.name}`)
        await Promise.all([lib.reload(), limits.reload()])
        window.setTimeout(() => setQueue((q) => q.filter((s) => s.key !== next.key)), 4000)
      })
      .catch((e: unknown) => {
        if (ctrl.signal.aborted) setQueue((q) => q.filter((s) => s.key !== next.key))
        else patch(next.key, { state: 'failed', ctrl: undefined, error: e instanceof Error ? e.message : String(e) })
      })
      .finally(() => { sendingNow.current = false; setQueue((q) => [...q]) })
  }, [queue])  // eslint-disable-line react-hooks/exhaustive-deps

  // Leaving the page mid-upload would lose it; the browser asks first.
  const active = queue.some((s) => s.state === 'sending' || s.state === 'waiting')
  useUnsaved(active)

  const kidsOf = (id: number) => (lib.data ?? []).filter((m) => m.parent_id === id)
  const reloadAll = async () => { await Promise.all([lib.reload(), jobs.reload()]) }
  const mayDesign = can(me, 'library.write')
  const [acts, setActs] = useState<HTMLElement | null>(null)
  useEffect(() => setActs(document.getElementById('studio-acts')), [])

  return (
    <>
      {mayDesign && acts && createPortal(<>
        <button className="btn sm" onClick={() => setMake(true)}><Icon name="spark" size={18} />Make a picture</button>
      </>, acts)}
      <div className="upload-zone">
        {can(me, 'library.write') && (
          <label className={`drop ${over ? 'over' : ''}`} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files) }}>
            <span className="glyph gold"><Icon name="upload" size={20} /></span>
            <span className="row-main"><span className="row-title">Add files</span><span className="muted">Tap to choose, or drop recordings and pictures here.</span></span>
            <input ref={input} type="file" multiple hidden onChange={(e) => upload(e.target.files)} aria-label="Add files" />
          </label>
        )}
        {can(me, 'library.write') && limits.data && (
          <div className="spread limit-line">
            <span className="faint">Files up to {gb(limits.data.upload_limit_mb)} · {gb(limits.data.free_mb)} free on the server</span>
            {can(me, 'library.settings') && <button className="link-btn" onClick={() => setLimitOpen(true)}>Change limit</button>}
          </div>
        )}
        {queue.length > 0 && (
          <div className="list uploads" aria-live="polite">
            {queue.map((s) => <UploadRow key={s.key} s={s} onCancel={() => s.ctrl?.abort()}
              onRetry={() => patch(s.key, { state: 'waiting', error: undefined, p: undefined })}
              onDismiss={() => setQueue((q) => q.filter((x) => x.key !== s.key))} />)}
          </div>
        )}
      </div>
      {lib.data === null ? <Skeleton rows={2} height={140} /> : lib.data.filter((m) => !m.design_id).length === 0 ? (
        <Empty icon="library" title="No files yet">Recordings, pictures and documents you add live here and can be attached to content.</Empty>
      ) : (
        <FileManager media={lib.data} designs={[]} tz={tz} canDelete={can(me, 'library.delete')}
          onOpenMedia={(m) => { setSel(m); setConfirm(false); setBlockers([]) }} onOpenDesign={() => undefined} onOpenTranscript={setTx}
          onChanged={async () => { await lib.reload() }} />
      )}
      {sel && (
        <Sheet title={sel.title} eyebrow={sel.kind} onClose={() => setSel(null)}>
          {can(me, 'library.write') && <RenameForm m={sel} onSaved={async (m) => { setSel(m); await lib.reload() }} />}
          {sel.offloaded ? <p className="muted">This recording is on the NAS, so it can't be played here until it is brought back.</p> : <Preview m={sel} />}
          <p className="muted">{sel.content_type} · {bytes(sel.size)} · added {dateShort(sel.created_at, tz)}{sel.generated ? ' · Generated by the picture service' : ''}</p>
          {sel.kind === 'image' && <AltForm key={sel.id} m={sel} canEdit={can(me, 'library.write')} onSaved={async (m) => { setSel(m); await lib.reload() }} />}
          <UsePanel key={sel.id} m={sel} onOpen={() => setSel(null)} />
          {sel.kind === 'recording' && sel.parent_id === null && (
            <NasPanel m={sel} canWrite={can(me, 'library.write')} onSaved={async (m) => { setSel(m); await lib.reload() }} />
          )}
          {sel.kind === 'recording' && (
            <TranscriptPanel media={sel} files={kidsOf(sel.id)} job={(jobs.data ?? []).find((j) => j.kind === 'transcribe' && j.subject.media_id === sel.id)}
              canQueue={(kinds.data ?? []).includes('transcribe')} onChanged={reloadAll} />
          )}
          {sel.kind === 'recording' && (
            <DraftsPanel media={sel} hasTranscript={kidsOf(sel.id).some((f) => f.filename === 'transcript.json')}
              job={(jobs.data ?? []).find((j) => j.kind === 'draft' && j.subject.media_id === sel.id)}
              canQueue={(kinds.data ?? []).includes('draft')} onChanged={reloadAll} onOpen={() => setSel(null)} />
          )}
          {blockers.length > 0 && (
            <Notice tone="warn">
              <strong>This file is still needed, so it wasn't deleted.</strong>
              <div className="stack-s" style={{ marginTop: '.4rem' }}>
                {blockers.map((b, i) => (
                  <div key={i}>{b.text}{' '}
                    <button type="button" className="btn sm" onClick={() => { setSel(null); setBlockers([]); go(b.go.tab as never, (b.go.open ?? undefined) as never) }}>Open</button>
                  </div>
                ))}
              </div>
            </Notice>
          )}
          <div className="cluster">
            {!sel.offloaded && <a className="btn primary" href={`/api/library/${sel.id}/file`}><Icon name="upload" size={18} />Download</a>}
            {!sel.offloaded && <ShareButton target={{ kind: 'media', media_id: sel.id }} title={sel.title} />}
            {can(me, 'library.delete') && (confirm
              ? <><button className="btn danger" disabled={busy} onClick={async () => {
                setBlockers([])
                try { await api.deleteMedia(sel.id); toast('Deleted'); setSel(null); await lib.reload() }
                catch (e) {
                  if (e instanceof ApiError && e.blockers.length) setBlockers(e.blockers)
                  else toast(e instanceof Error ? e.message : String(e), 'bad')
                }
                setConfirm(false)
              }}>Yes, delete</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
              : <button className="btn danger" onClick={() => setConfirm(true)}>Delete</button>)}
          </div>
        </Sheet>
      )}
      {tx && <TranscriptSheet set={tx} tz={tz} onClose={() => setTx(null)} onOpenRecording={(m) => { setTx(null); setSel(m); setConfirm(false); setBlockers([]) }}
        onChanged={async () => { await lib.reload() }} />}
      {make && <MakeSheet onClose={() => setMake(false)} onMade={async () => { await lib.reload() }} />}
      {limitOpen && limits.data && <LimitSheet limits={limits.data} onClose={() => setLimitOpen(false)} onSaved={async () => { await limits.reload(); setLimitOpen(false) }} />}
    </>
  )
}

/** A saved thumbnail: look at it, put it with a schedule and a few tags, see where it was used, use it on the next
 *  service in one tap, copy it with new words, edit, download or delete it. */
export function DesignSheet({ d, template, series = [], onClose, onEdit, onDeleted, onChanged, onDuplicate }: {
  d: DesignRow; template?: string; series?: { id: number; name: string }[]; onClose: () => void; onEdit: () => void; onDeleted: () => void
  onChanged?: (d: DesignRow) => void; onDuplicate?: () => void
}) {
  const { me, content, entries, refresh, go } = useStore()
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const [tag, setTag] = useState('')
  const [row, setRow] = useState(d)
  const tz = me.org.timezone
  const write = can(me, 'library.write')
  const mine = can(me, 'library.delete') || write
  const wide = row.width === 1280 && row.height === 720
  const next = wide ? nextService(content, entries, row.series_id) : null
  const nextRev = next?.c.revisions[next.c.revisions.length - 1]
  const already = !!nextRev && nextRev.thumbnail_id === row.media_id
  const save = async (b: { series_id?: number | null; tags?: string[] }, msg: string) => {
    const r = await run(() => api.tagDesign(row.id, b), msg)
    if (r) { setRow(r); onChanged?.(r) }
  }
  const tags = row.tags ?? []
  const used = row.used_on ?? []
  return (
    <Sheet title={row.name} eyebrow="Thumbnail" onClose={onClose}>
      {row.media_id && <img src={`/api/library/${row.media_id}/file?v=${row.version}`} alt={row.name} style={{ width: '100%', borderRadius: 12, boxShadow: 'var(--shadow-1)' }} />}
      <p className="muted" style={{ margin: 0 }}>{row.width} × {row.height} · saved {dateShort(row.updated_at, tz)}{template ? <> · made from the template “{template}”</> : ''}.</p>

      <div className="stack-s">
        <span className="eyebrow">Used on</span>
        {used.length === 0 ? <span className="faint">Not used yet.</span> : (
          <div className="list">
            {used.map((u) => (
              <button key={u.content_id} className="row" style={{ minHeight: 0 }} onClick={() => { onClose(); go('content', { content: u.content_id }) }}>
                <Glyph name={u.kind === 'broadcast' ? 'video' : 'content'} tone={u.aired ? 'ok' : ''} />
                <span className="row-main"><span className="row-title clip">{u.title || 'Untitled'}</span>
                  <span className="faint">{u.at ? `${u.aired ? 'Aired' : 'Airs'} ${dateShort(u.at, tz)}` : `Chosen ${dateShort(u.chosen_at, tz)}, not on the calendar`}</span></span>
                <span className="chev"><Icon name="chevron" size={18} /></span>
              </button>
            ))}
          </div>
        )}
      </div>

      {wide && write && (
        <div className="stack-s">
          <span className="eyebrow">Reuse it</span>
          {next ? (
            <button className="opt-row" disabled={busy || already} onClick={() => void run(async () => {
              await api.setCovers(next.c.id, { expected_rev: nextRev!.rev, upcoming_mode: 'custom', upcoming_thumbnail_id: row.media_id! })
              await refresh()
              const fresh = await api.design(row.id)
              setRow(fresh); onChanged?.(fresh)
            }, 'Thumbnail chosen. It needs approving with the rest of the service.')}>
              <Icon name="check" size={20} />
              <span className="row-main"><strong>{already ? `It's on ${next.c.title || 'the next service'}` : 'Use as it is on the next service'}</strong>
                <span className="faint">{next.c.title || 'Untitled'} · {dateShort(next.at, tz)}. {already ? 'Already chosen.' : 'It still needs an Admin to approve it.'}</span></span>
            </button>
          ) : <span className="faint">No live service is coming up to put it on.</span>}
          {onDuplicate && (
            <button className="opt-row" onClick={onDuplicate}>
              <Icon name="copy" size={20} />
              <span className="row-main"><strong>Copy it and change the words</strong><span className="faint">Same look, a new title and date. This one stays as it is.</span></span>
            </button>
          )}
        </div>
      )}

      <div className="stack-s">
        <span className="eyebrow">Schedule and tags</span>
        {write ? (
          <>
            <select className="select" aria-label="Schedule" value={row.series_id ?? ''} disabled={busy}
              onChange={(e) => void save({ series_id: e.target.value ? Number(e.target.value) : null }, 'Saved')}>
              <option value="">Not with a schedule</option>
              {series.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}
            </select>
            <div className="chip-row" aria-label="Tags">
              {tags.map((t) => <button key={t} className="chip" aria-label={`Remove ${t}`} disabled={busy} onClick={() => void save({ tags: tags.filter((x) => x !== t) }, 'Tag removed')}>{t} <Icon name="x" size={12} /></button>)}
              <form className="cluster" onSubmit={(e) => { e.preventDefault(); if (tag.trim()) { void save({ tags: [...tags, tag.trim()] }, 'Tag added'); setTag('') } }}>
                <input className="input sm" style={{ width: 150 }} value={tag} maxLength={40} placeholder="Add a tag" aria-label="Add a tag" onChange={(e) => setTag(e.target.value)} />
              </form>
            </div>
          </>
        ) : <span className="faint">{[series.find((x) => x.id === row.series_id)?.name, ...tags].filter(Boolean).join(' · ') || 'None'}</span>}
      </div>

      <div className="cluster">
        {write && <button className="btn primary" onClick={onEdit}><Icon name="edit" size={18} />Edit thumbnail</button>}
        {row.media_id && <a className="btn" href={`/api/library/${row.media_id}/file`} download><Icon name="upload" size={18} />Download</a>}
        {row.media_id && <ShareButton target={{ kind: 'media', media_id: row.media_id }} title={row.name} />}
        {mine && (confirm
          ? <><button className="btn danger" disabled={busy} onClick={async () => {
              const r = await run(() => api.deleteDesign(row.id), 'Thumbnail deleted')
              if (r) onDeleted()
            }}>Yes, delete</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
          : <button className="btn danger" onClick={() => setConfirm(true)}><Icon name="trash" size={18} />Delete</button>)}
      </div>
      {confirm && <p className="faint" style={{ margin: 0 }}>{used.length ? `It is the thumbnail of ${used.length === 1 ? 'one service or post' : `${used.length} services or posts`}; that picture stays in the Library so nothing scheduled changes.` : 'If a post or broadcast uses this picture as its thumbnail, the picture stays in the Library so nothing scheduled changes.'}</p>}
    </Sheet>
  )
}

function UploadRow({ s, onCancel, onRetry, onDismiss }: { s: Sending; onCancel: () => void; onRetry: () => void; onDismiss: () => void }) {
  const pct = s.p && s.p.total ? Math.min(100, Math.floor((s.p.sent / s.p.total) * 100)) : 0
  const tone = s.state === 'failed' ? 'bad' : s.state === 'done' ? 'ok' : 'gold'
  return (
    <div className={`row upload ${s.state}`}>
      <Glyph name={s.state === 'done' ? 'check' : s.state === 'failed' ? 'alert' : 'upload'} tone={tone} />
      <span className="row-main">
        <span className="spread"><span className="row-title clip">{s.name}</span>
          <span className="faint num">{s.state === 'sending' ? `${pct}%` : s.state === 'done' ? 'Added' : s.state === 'waiting' ? 'Waiting' : ''}</span></span>
        {(s.state === 'sending' || s.state === 'done') && (
          <span className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={s.state === 'done' ? 100 : pct} aria-label={`Uploading ${s.name}`}>
            <span style={{ width: `${s.state === 'done' ? 100 : pct}%` }} />
          </span>
        )}
        <span className="faint">
          {s.state === 'sending' && s.p?.retrying ? `${bytes(s.p.sent)} of ${bytes(s.size)} · connection dropped, picking up where it left off…`
            : s.state === 'sending' && s.p ? `${bytes(s.p.sent)} of ${bytes(s.size)}${s.p.rate ? ` · ${bytes(s.p.rate)}/s · ${eta(s.p)}` : ''}`
            : s.state === 'failed' ? <span className="bad-ink">{s.error}</span>
            : bytes(s.size)}
        </span>
      </span>
      {s.state === 'sending' && <button className="btn sm" onClick={onCancel}>Cancel</button>}
      {s.state === 'failed' && (
        <span className="cluster">
          {s.file && !s.error?.includes('largest file') && <button className="btn sm" onClick={onRetry}>Try again</button>}
          <button className="icon-btn" aria-label="Dismiss" onClick={onDismiss}><Icon name="x" size={18} /></button>
        </span>
      )}
    </div>
  )
}

const PRESETS = [1, 2, 4, 8, 16]

function LimitSheet({ limits, onClose, onSaved }: { limits: UploadLimits; onClose: () => void; onSaved: () => void }) {
  const { busy, run } = useDo()
  const [value, setValue] = useState(String(Math.round((limits.upload_limit_mb / 1024) * 10) / 10))
  const mb = Math.round(Number(value) * 1024)
  const valid = Number.isFinite(mb) && mb >= 1 && mb <= limits.max_mb
  const tight = valid && mb > limits.free_mb - limits.reserve_mb
  return (
    <Sheet title="Upload limit" eyebrow="Library" onClose={onClose}>
      <p className="muted">The largest single file anyone in your organization can add. Big recordings go up in small pieces, so a long service works at any address, and an upload that drops carries on where it stopped.</p>
      <div className="seg" role="group" aria-label="Common sizes">
        {PRESETS.map((g) => <button key={g} aria-pressed={mb === g * 1024} onClick={() => setValue(String(g))}>{g} GB</button>)}
      </div>
      <label className="field"><span>Largest file, in GB</span>
        <input className="input" type="number" inputMode="decimal" min={0.1} max={limits.max_mb / 1024} step={0.5} value={value} onChange={(e) => setValue(e.target.value)} />
      </label>
      {!valid && <Notice tone="bad">Pick a size between 0.1 GB and {gb(limits.max_mb)}.</Notice>}
      {tight && <Notice tone="warn">The server has {gb(limits.free_mb)} free and keeps {gb(limits.reserve_mb)} for broadcasts, so a file this big wouldn't fit right now. It's refused before it's sent.</Notice>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || !valid} onClick={async () => { if (await run(() => api.setUploadLimit(mb), `Files up to ${gb(mb)}`)) onSaved() }}>Save</button>
        {limits.custom && <button className="btn" disabled={busy} onClick={async () => { if (await run(() => api.setUploadLimit(null), `Back to ${gb(limits.default_mb)}`)) onSaved() }}>Use the default ({gb(limits.default_mb)})</button>}
      </div>
    </Sheet>
  )
}

/** One plain-words status for a queued or running job: the stage, who has it, why it is still waiting, and why an earlier try stopped. */
export function JobStatus({ job, what, verb, onChanged }: { job: Job; what: string; verb: string; onChanged?: () => void | Promise<unknown> }) {
  const { me } = useStore()
  const { busy, run } = useDo()
  const startNow = () => {
    if (!window.confirm(`Start this now? ${job.waiting ? `It is waiting because: ${job.waiting.charAt(0).toLowerCase()}${job.waiting.slice(1)}. ` : ''}Heavy work during a service shares the server with the live broadcast.`)) return
    void run(async () => { await api.forceJob(job.id); await onChanged?.() }, 'Starting now')
  }
  const running = job.status === 'leased'
  const pct = Math.round(job.progress * 100)
  const tries = job.max_attempts ? ` of ${job.max_attempts}` : ''
  return (
    <div className="stack-s" data-testid="job-status">
      <Pill tone="gold">{running ? `${verb} ${pct}%${job.attempts > 1 ? ` (try ${job.attempts}${tries})` : ''}` : job.attempts > 0 ? `Waiting to try again (try ${job.attempts + 1}${tries})` : `Waiting to be ${what}`}</Pill>
      {running && (
        <div className="meter" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
          <div style={{ width: `${Math.max(2, pct)}%`, height: '100%', background: 'var(--accent, #2f6f4f)', transition: 'width .6s' }} />
        </div>
      )}
      {running && <p className="muted" style={{ margin: 0 }}>{job.stage || 'Starting'}{job.worker ? ` · on ${job.worker}` : ''}</p>}
      {!running && <p className="muted" style={{ margin: 0 }} data-testid="job-waiting">{job.waiting ? `${job.waiting}.` : 'It starts when an add-on that does this asks for work.'}</p>}
      {!running && job.held && can(me, 'jobs.force') && <div><button className="btn sm" disabled={busy} onClick={startNow} data-testid="job-start-now">Start now</button></div>}
      {job.attempts > 0 && job.error && <p className="muted" style={{ margin: 0 }}>{running ? `Try ${job.attempts - 1} stopped: ` : 'The last try stopped: '}{job.error}</p>}
    </div>
  )
}

function TranscriptPanel({ media, files, job, canQueue, onChanged }: { media: Media; files: Media[]; job?: Job; canQueue: boolean; onChanged: () => void }) {
  const doc = files.find((f) => f.filename === 'transcript.json')
  const { busy, run } = useDo()
  const [text, setText] = useState<Transcript | null>(null)
  const open = job && (job.status === 'queued' || job.status === 'leased')
  if (!doc && !open && !canQueue) return null
  return (
    <Section title="Transcript">
      {doc ? (
        <div className="stack-s">
          <div className="cluster" style={{ flexWrap: 'wrap' }}>
            <button className="btn sm" onClick={() => void run(async () => setText(await getTranscript(doc.id)))}>{text ? 'Reload' : 'Read it'}</button>
          </div>
          <FormatPicker set={{ parentId: media.id, recording: media, files }} />
          {text && (
            <div className="transcript scroll">
              {text.segments.length === 0 ? <p className="muted">No speech was found.</p> : text.segments.map((s, i) => (
                <p key={i} style={{ margin: '0 0 8px' }}><span className="faint num">{clock(s.start)}</span>{'  '}{s.text}</p>
              ))}
            </div>
          )}
        </div>
      ) : open ? (
        <div className="stack-s">
          <JobStatus job={job} what="transcribed" verb="Transcribing" onChanged={onChanged} />
        </div>
      ) : (
        <div className="stack-s">
          {job?.status === 'failed' && <p className="muted"><Pill tone="bad">Failed</Pill>{' '}{job.error || 'No reason was given.'}</p>}
          <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.createJob('transcribe', { media_id: media.id }); onChanged() }, 'Queued')}>{job?.status === 'failed' ? 'Try again' : 'Transcribe'}</button>
        </div>
      )}
    </Section>
  )
}

const DRAFT_PARTS = [
  { key: 'video', label: 'Video title and description' },
  { key: 'clips', label: 'Clip captions (3 to 5 moments)' },
  { key: 'post', label: 'Website post (short summary of the message)' },
  { key: 'quotes', label: 'Quote posts (2 or 3 lines said in the message, each with a picture)' },
  { key: 'reminder', label: 'A midweek reminder for the next service' },
]

/** Drafts the AI wrote from this recording, waiting for a person. Tapping one opens it in Content to approve. */
function DraftsPanel({ media, hasTranscript, job, canQueue, onChanged, onOpen }: { media: Media; hasTranscript: boolean; job?: Job; canQueue: boolean; onChanged: () => Promise<void>; onOpen: () => void }) {
  const { me, content, entries, go, refresh } = useStore()
  const { busy, run } = useDo()
  const [pick, setPick] = useState<Set<string>>(new Set(DRAFT_PARTS.map((p) => p.key)))
  const mine = content.filter((c) => !c.archived_at && aiOf(c.revisions[0])?.recording_id === media.id).sort((a, b) => a.id - b.id)
  const open = job && (job.status === 'queued' || job.status === 'leased')
  if (!mine.length && !open && !canQueue) return null
  const waiting = mine.filter((c) => ['needs', 'edited'].includes(stageOf(c, entries))).length
  return (
    <Section title="AI drafts" count={mine.length || ''}>
      <div className="stack-s">
        {open ? <div><Pill tone="gold">{job.status === 'leased' ? 'Writing drafts…' : 'Waiting to write drafts'}</Pill></div>
          : job?.status === 'failed' ? <p className="muted">The last try didn't work{job.error ? `: ${job.error}` : ''}.</p>
          : mine.length > 0 ? <p className="muted">{waiting ? `${waiting} waiting for your approval. Nothing is posted until a person approves it.` : 'All reviewed.'}</p>
          : null}
        {mine.length > 0 && (
          <div className="list">
            {mine.map((c) => {
              const ai = aiOf(c.revisions[0])!
              const last = c.revisions[c.revisions.length - 1]
              const st = stageOf(c, entries)
              return (
                <button className="row" key={c.id} onClick={() => { onOpen(); go('content', { content: c.id }) }}>
                  <Glyph name={ai.part === 'video' || last.media_id ? 'video' : 'spark'} tone={STAGE_TONE[st] === 'warn' ? 'warn' : ''} />
                  <span className="row-main">
                    <span className="row-title clip">{ai.part === 'video' || ai.part === 'article' ? c.title : `Clip at ${clock(ai.start ?? 0)}–${clock(ai.end ?? 0)}`}</span>
                    <span className="muted clip">{ai.part === 'clip' && last.media_id ? 'Video ready · ' : ''}{last.body}</span>
                  </span>
                  <Pill tone={STAGE_TONE[st]}>{st === 'needs' || st === 'edited' ? 'To approve' : STAGE_LABEL[st]}</Pill>
                </button>
              )
            })}
          </div>
        )}
        {canQueue && can(me, 'jobs.create') && !open && (
          <div className="stack-s">
            <span className="row-title">{mine.length ? 'Write more drafts' : 'Choose what to write'}</span>
            {DRAFT_PARTS.map((p) => (
              <label className="check" key={p.key}>
                <input type="checkbox" checked={pick.has(p.key)} onChange={() => setPick((s) => { const n = new Set(s); if (n.has(p.key)) n.delete(p.key); else n.add(p.key); return n })} />
                <span className="ctag">{p.label}</span>
              </label>
            ))}
            <div className="cluster">
              <button className="btn sm" disabled={busy || !hasTranscript || pick.size === 0} onClick={() => void run(async () => { await api.createJob('draft', { media_id: media.id }, { parts: DRAFT_PARTS.filter((p) => pick.has(p.key)).map((p) => p.key) }); await onChanged(); await refresh() }, 'Writing drafts')}>
                <Icon name="spark" size={16} />Write selected
              </button>
              {!hasTranscript && <span className="faint">Needs a transcript first.</span>}
            </div>
          </div>
        )}
      </div>
    </Section>
  )
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** Where a recording lives. The NAS add-on moves aired recordings off the server a week after they air; Keep stops that. */
function NasPanel({ m, canWrite, onSaved }: { m: Media; canWrite: boolean; onSaved: (m: Media) => Promise<void> }) {
  const { busy, run } = useDo()
  useEffect(() => {  // while a file is coming back, look again every 15 seconds
    if (!m.restoring && !m.moving) return
    const t = setInterval(async () => { try { await onSaved(await api.media(m.id)) } catch { /* try again next time */ } }, 15000)
    return () => clearInterval(t)
  }, [m.restoring, m.moving, m.id]) // eslint-disable-line react-hooks/exhaustive-deps
  if (!m.offloaded && !canWrite) return null
  return (
    <Section title="Storage">
      {m.offloaded ? (
        <div className="stack-s">
          <p className="muted">{m.restoring ? 'It is being brought back from the NAS. This can take a while for a long recording.' : 'This recording is on the NAS. Scheduling it brings it back by itself, or you can bring it back now.'}</p>
          {canWrite && !m.restoring && <div><button className="btn" disabled={busy} onClick={async () => { const r = await run(() => api.restoreMedia(m.id), 'Bringing it back'); if (r) await onSaved(r) }}>Bring it back</button></div>}
        </div>
      ) : (
        <div className="stack-s">
        {m.moving && <p className="muted">Being moved to the NAS. This can take a while for a long recording.</p>}
        {!m.keep && !m.moving && m.parent_id === null && (
          <div className="stack-s">
            <div><button className="btn" disabled={busy} onClick={async () => { const r = await run(() => api.moveMedia(m.id), 'Moving it to the NAS'); if (r) await onSaved(r) }}>Move to the NAS now</button></div>
            <span className="faint">Otherwise it moves by itself a week after it airs. It stays here while it is scheduled or tagged for a weekly service.</span>
          </div>
        )}
        <label className="check">
          <input type="checkbox" checked={m.keep} disabled={busy} onChange={async (e) => { const r = await run(() => api.setKeep(m.id, e.target.checked), e.target.checked ? 'Kept on the server' : 'Can move to the NAS'); if (r) await onSaved(r) }} />
          <span>Keep on this server <span className="faint">(never move it to the NAS)</span></span>
        </label>
        </div>
      )}
    </Section>
  )
}

/** Renames a library item. Only the label changes; the file and anything approved that uses it stay the same. */
function AltForm({ m, canEdit, onSaved }: { m: Media; canEdit: boolean; onSaved: (m: Media) => Promise<void> }) {
  const [alt, setAlt] = useState(m.alt ?? '')
  const { busy, run } = useDo()
  if (!canEdit) return m.alt ? <p className="muted">Description: {m.alt}</p> : null
  return (
    <form className="stack-s" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => api.setAlt(m.id, alt.trim()), 'Description saved'); if (r) await onSaved(r) }}>
      <Field label="Description for people who can't see it"><input className="input" value={alt} onChange={(e) => setAlt(e.target.value)} maxLength={500} placeholder="What the picture shows" /></Field>
      {alt.trim() !== (m.alt ?? '') && <div><button className="btn sm primary" disabled={busy}>Save description</button></div>}
    </form>
  )
}

const SHAPES: { id: string; label: string }[] = [{ id: 'landscape', label: 'Wide' }, { id: 'square', label: 'Square' }, { id: 'portrait', label: 'Tall' }]

function MakeSheet({ onClose, onMade }: { onClose: () => void; onMade: () => Promise<void> }) {
  const { me, go } = useStore()
  const info = useLoad(() => api.pictures())
  const { busy, run } = useDo()
  const [prompt, setPrompt] = useState('')
  const [shape, setShape] = useState('landscape')
  const [count, setCount] = useState(2)
  const [made, setMade] = useState<Media[]>([])
  const d = info.data
  const left = d ? Math.max(0, d.monthly_cap - d.used) : 0
  return (
    <Sheet title="Make a picture" eyebrow="Backgrounds" onClose={onClose}>
      {d && !d.configured && (
        <Notice tone="warn">No picture service is set up yet. {can(me, 'library.settings') ? <button className="link-btn" onClick={() => { onClose(); go('pictures') }}>Add the key in Settings</button> : 'Ask an owner or admin to add it in Settings.'}</Notice>
      )}
      <p className="muted">Describe a scene, light or texture in your own words. Your brand colours are added, and there is no lettering: words go on in the designer.{d?.no_faces ? ' Your setting allows only backgrounds and typography, so no people.' : ''}</p>
      <Field label="What should it look like?"><textarea className="input" rows={3} maxLength={600} value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Golden light over a quiet hillside at dawn" /></Field>
      <div className="seg" role="group" aria-label="Shape">
        {SHAPES.map((s) => <button key={s.id} aria-pressed={shape === s.id} onClick={() => setShape(s.id)}>{s.label}</button>)}
      </div>
      <div className="seg" role="group" aria-label="How many">
        {[1, 2, 3, 4].map((n) => <button key={n} aria-pressed={count === n} onClick={() => setCount(n)}>{n}</button>)}
      </div>
      {d && <span className="faint">{d.used} of {d.monthly_cap} pictures used this month. {left === 0 ? 'The limit is reached.' : ''}</span>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || !d?.configured || prompt.trim().length < 3 || count > left}
          onClick={async () => { const r = await run(() => api.makePictures({ prompt: prompt.trim(), shape, count }), 'Made'); if (r) { setMade(r.items); await Promise.all([info.reload(), onMade()]) } }}>
          {busy ? 'Making…' : `Make ${count}`}
        </button>
      </div>
      {made.length > 0 && (
        <div className="grid">
          {made.map((m) => (
            <div className="tile" key={m.id}><span className="thumb"><img src={`/api/library/${m.id}/file`} alt={m.alt ?? ''} /><span className="gen-tag">Generated</span></span></div>
          ))}
        </div>
      )}
      {made.length > 0 && <span className="faint">Saved to the library. Use them as a background in the designer.</span>}
    </Sheet>
  )
}

function RenameForm({ m, onSaved }: { m: Media; onSaved: (m: Media) => Promise<void> }) {
  const [title, setTitle] = useState(m.title)
  const [open, setOpen] = useState(false)
  const { busy, run } = useDo()
  if (!open) return <div><button className="btn sm quiet" onClick={() => { setTitle(m.title); setOpen(true) }}><Icon name="edit" size={16} />Rename</button></div>
  return (
    <form className="stack-s" onSubmit={async (e) => {
      e.preventDefault()
      const r = await run(() => api.renameMedia(m.id, title.trim()), 'Renamed')
      if (r) { await onSaved(r); setOpen(false) }
    }}>
      <Field label="Name"><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} required autoFocus /></Field>
      <span className="faint">Only the name changes. The file, and anything approved that uses it, stays the same.</span>
      <div className="cluster">
        <button className="btn primary" disabled={busy || !title.trim() || title.trim() === m.title}>Save name</button>
        <button type="button" className="btn" onClick={() => setOpen(false)}>Cancel</button>
      </div>
    </form>
  )
}
