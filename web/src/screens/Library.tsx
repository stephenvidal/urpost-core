import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { aiOf, api, can, type DesignRow, getTranscript, type Job, type Media, type Transcript } from '../api'
import { STAGE_LABEL, STAGE_TONE, stageOf, useStore } from '../store'
import { bytes, dateShort, Empty, Field, Glyph, Icon, PageHead, Pill, Section, Sheet, Skeleton, useDo, useLoad, type IconName } from '../ui'

export const Designer = lazy(() => import('./Designer'))

const iconFor = (k: string, t: string): IconName => (t.startsWith('image/') ? 'image' : k === 'recording' || t.startsWith('video/') || t.startsWith('audio/') ? 'video' : 'file')

export function LibraryScreen() {
  const { me } = useStore()
  const lib = useLoad(() => api.library())
  const { busy, run } = useDo()
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const jobs = useLoad(() => api.jobs().catch(() => [] as Job[]))  // only people who queue work can see jobs
  const kinds = useLoad(() => api.jobKinds().catch(() => [] as string[]))
  const [sel, setSel] = useState<Media | null>(null)
  const [confirm, setConfirm] = useState(false)
  const designs = useLoad(() => api.designs())
  const [studio, setStudio] = useState<{ id?: number } | null>(null)
  const [design, setDesign] = useState<DesignRow | null>(null)
  const tz = me.org.timezone
  const { refresh } = useStore()

  // While this recording's transcript or drafts are being made, keep its sheet up to date.
  const working = !!sel && (jobs.data ?? []).some((j) => j.subject.media_id === sel.id && (j.status === 'queued' || j.status === 'leased'))
  useEffect(() => {
    if (!working) return
    const t = window.setInterval(() => { void jobs.reload(); void lib.reload(); void refresh() }, 5000)
    return () => window.clearInterval(t)
  }, [working])  // eslint-disable-line react-hooks/exhaustive-deps

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    for (const file of Array.from(files)) {
      const kind = file.type.startsWith('video/') || file.type.startsWith('audio/') ? 'recording' : file.type.startsWith('image/') ? 'image' : 'file'
      await run(() => api.upload(file, file.name, kind), `Added ${file.name}`)
    }
    if (input.current) input.current.value = ''
    await lib.reload()
  }

  // Files an add-on made (transcripts, captions) live inside their recording's sheet, not as tiles of their own.
  const ids = new Set((lib.data ?? []).map((m) => m.id))
  // A design's picture is shown with its design, not again among the files.
  const tiles = (lib.data ?? []).filter((m) => (m.parent_id === null || !ids.has(m.parent_id)) && !m.design_id)
  const kidsOf = (id: number) => (lib.data ?? []).filter((m) => m.parent_id === id)
  const reloadAll = async () => { await Promise.all([lib.reload(), jobs.reload()]) }
  const mayDesign = can(me, 'library.write')

  return (
    <>
      <PageHead eyebrow="Library" title="Files">
        {mayDesign && <button className="btn sm quiet" onClick={() => setStudio({})}><Icon name="brush" size={18} />New design</button>}
      </PageHead>
      {(mayDesign || (designs.data ?? []).length > 0) && (
        <Section title="Designs" count={designs.data?.length || ''}>
          {designs.data === null ? <Skeleton rows={1} height={150} /> : (
            <div className="design-strip">
              {mayDesign && (
                <button className="tile new-design" onClick={() => setStudio({})}>
                  <span className="thumb wide"><Icon name="brush" size={30} /></span>
                  <span className="meta"><span className="row-title">New design</span><span className="faint">Thumbnails and title cards</span></span>
                </button>
              )}
              {designs.data.map((d) => (
                <button className="tile" key={d.id} onClick={() => setDesign(d)}>
                  <span className="thumb wide">{d.media_id ? <img src={`/api/library/${d.media_id}/file?v=${d.version}`} alt="" loading="lazy" /> : <Icon name="image" size={30} />}</span>
                  <span className="meta"><span className="row-title clip">{d.name}</span><span className="faint num">{d.width} × {d.height} · {dateShort(d.updated_at, tz)}</span></span>
                </button>
              ))}
            </div>
          )}
        </Section>
      )}
      {can(me, 'library.write') && (
        <label className={`drop ${over ? 'over' : ''}`} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); void upload(e.dataTransfer.files) }}>
          <span className="glyph gold"><Icon name="upload" size={20} /></span>
          <span className="row-main"><span className="row-title">{busy ? 'Uploading…' : 'Add files'}</span><span className="muted">Tap to choose, or drop recordings and pictures here.</span></span>
          <input ref={input} type="file" multiple hidden disabled={busy} onChange={(e) => void upload(e.target.files)} aria-label="Add files" />
        </label>
      )}
      {lib.data === null ? <Skeleton rows={2} height={140} /> : lib.data.length === 0 ? (
        <Empty icon="library" title="No files yet">Recordings, pictures and documents you add live here and can be attached to content.</Empty>
      ) : (
        <div className="grid">
          {tiles.map((m) => (
            <button className="tile" key={m.id} onClick={() => { setSel(m); setConfirm(false) }}>
              <span className="thumb">{m.content_type.startsWith('image/') ? <img src={`/api/library/${m.id}/file`} alt="" loading="lazy" /> : <Icon name={iconFor(m.kind, m.content_type)} size={32} />}</span>
              <span className="meta"><span className="row-title clip">{m.title}</span><span className="faint">{bytes(m.size)} · {dateShort(m.created_at, tz)}</span></span>
            </button>
          ))}
        </div>
      )}
      {sel && (
        <Sheet title={sel.title} eyebrow={sel.kind} onClose={() => setSel(null)}>
          {can(me, 'library.write') && <RenameForm m={sel} onSaved={async (m) => { setSel(m); await lib.reload() }} />}
          {sel.content_type.startsWith('image/') && <img src={`/api/library/${sel.id}/file`} alt={sel.title} style={{ width: '100%', borderRadius: 12 }} />}
          <p className="muted">{sel.content_type} · {bytes(sel.size)} · added {dateShort(sel.created_at, tz)}</p>
          {sel.kind === 'recording' && (
            <TranscriptPanel media={sel} files={kidsOf(sel.id)} job={(jobs.data ?? []).find((j) => j.kind === 'transcribe' && j.subject.media_id === sel.id)}
              canQueue={(kinds.data ?? []).includes('transcribe')} onChanged={reloadAll} />
          )}
          {sel.kind === 'recording' && (
            <DraftsPanel media={sel} hasTranscript={kidsOf(sel.id).some((f) => f.filename === 'transcript.json')}
              job={(jobs.data ?? []).find((j) => j.kind === 'draft' && j.subject.media_id === sel.id)}
              canQueue={(kinds.data ?? []).includes('draft')} onChanged={reloadAll} onOpen={() => setSel(null)} />
          )}
          <div className="cluster">
            <a className="btn primary" href={`/api/library/${sel.id}/file`}><Icon name="upload" size={18} />Download</a>
            {can(me, 'library.delete') && (confirm
              ? <><button className="btn danger" disabled={busy} onClick={async () => { if (await run(() => api.deleteMedia(sel.id), 'Deleted')) { setSel(null); await lib.reload() } }}>Yes, delete</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
              : <button className="btn danger" onClick={() => setConfirm(true)}>Delete</button>)}
          </div>
        </Sheet>
      )}
      {design && <DesignSheet d={design} onClose={() => setDesign(null)} onEdit={() => { setStudio({ id: design.id }); setDesign(null) }}
        onDeleted={async () => { setDesign(null); await Promise.all([designs.reload(), lib.reload()]) }} />}
      {studio && (
        <Suspense fallback={<div className="studio"><Skeleton rows={2} height={200} /></div>}>
          <Designer designId={studio.id} onClose={() => { setStudio(null); void designs.reload() }} onSaved={() => { void designs.reload(); void lib.reload() }} />
        </Suspense>
      )}
    </>
  )
}

function DesignSheet({ d, onClose, onEdit, onDeleted }: { d: DesignRow; onClose: () => void; onEdit: () => void; onDeleted: () => void }) {
  const { me } = useStore()
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const mine = can(me, 'library.delete') || can(me, 'library.write')
  return (
    <Sheet title={d.name} eyebrow="Design" onClose={onClose}>
      {d.media_id && <img src={`/api/library/${d.media_id}/file?v=${d.version}`} alt={d.name} style={{ width: '100%', borderRadius: 12, boxShadow: 'var(--shadow-1)' }} />}
      <p className="muted" style={{ margin: 0 }}>{d.width} × {d.height} · saved {dateShort(d.updated_at, me.org.timezone)}. Choose it as a thumbnail from a post or broadcast in Content.</p>
      <div className="cluster">
        {can(me, 'library.write') && <button className="btn primary" onClick={onEdit}><Icon name="edit" size={18} />Edit design</button>}
        {d.media_id && <a className="btn" href={`/api/library/${d.media_id}/file`} download><Icon name="upload" size={18} />Download</a>}
        {mine && (confirm
          ? <><button className="btn danger" disabled={busy} onClick={async () => {
              const r = await run(() => api.deleteDesign(d.id), 'Design deleted')
              if (r) onDeleted()
            }}>Yes, delete</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
          : <button className="btn danger" onClick={() => setConfirm(true)}><Icon name="trash" size={18} />Delete</button>)}
      </div>
      {confirm && <p className="faint" style={{ margin: 0 }}>If a post or broadcast uses this picture as its thumbnail, the picture stays in the Library so nothing scheduled changes.</p>}
    </Sheet>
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
            {files.filter((f) => f.filename.startsWith('captions.')).map((f) => <a key={f.id} className="btn sm quiet" href={`/api/library/${f.id}/file`}>{f.filename}</a>)}
          </div>
          {text && (
            <div className="transcript" style={{ maxHeight: 280, overflow: 'auto' }}>
              {text.segments.length === 0 ? <p className="muted">No speech was found.</p> : text.segments.map((s, i) => (
                <p key={i} style={{ margin: '0 0 8px' }}><span className="faint num">{clock(s.start)}</span>{'  '}{s.text}</p>
              ))}
            </div>
          )}
        </div>
      ) : open ? (
        <Pill tone="gold">{job.status === 'leased' ? `Transcribing ${Math.round(job.progress * 100)}%` : 'Waiting to be transcribed'}</Pill>
      ) : (
        <div className="stack-s">
          {job?.status === 'failed' && <p className="muted">The last try failed{job.error ? `: ${job.error}` : ''}.</p>}
          <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.createJob('transcribe', { media_id: media.id }); onChanged() }, 'Queued')}>Transcribe</button>
        </div>
      )}
    </Section>
  )
}

/** Drafts the AI wrote from this recording, waiting for a person. Tapping one opens it in Content to approve. */
function DraftsPanel({ media, hasTranscript, job, canQueue, onChanged, onOpen }: { media: Media; hasTranscript: boolean; job?: Job; canQueue: boolean; onChanged: () => Promise<void>; onOpen: () => void }) {
  const { me, content, entries, go, refresh } = useStore()
  const { busy, run } = useDo()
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
                    <span className="row-title clip">{ai.part === 'video' ? c.title : `Clip at ${clock(ai.start ?? 0)}–${clock(ai.end ?? 0)}`}</span>
                    <span className="muted clip">{ai.part === 'clip' && last.media_id ? 'Video ready · ' : ''}{last.body}</span>
                  </span>
                  <Pill tone={STAGE_TONE[st]}>{st === 'needs' || st === 'edited' ? 'To approve' : STAGE_LABEL[st]}</Pill>
                </button>
              )
            })}
          </div>
        )}
        {canQueue && can(me, 'jobs.create') && !open && (
          <div className="cluster">
            <button className="btn sm" disabled={busy || !hasTranscript} onClick={() => void run(async () => { await api.createJob('draft', { media_id: media.id }); await onChanged(); await refresh() }, 'Writing drafts')}>
              <Icon name="spark" size={16} />{mine.length ? 'Write new drafts' : 'Write drafts'}
            </button>
            {!hasTranscript && <span className="faint">Needs a transcript first.</span>}
          </div>
        )}
      </div>
    </Section>
  )
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** Renames a library item. Only the label changes; the file and anything approved that uses it stay the same. */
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
