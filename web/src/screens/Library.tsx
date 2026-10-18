import { useRef, useState } from 'react'
import { api, can, type Media } from '../api'
import { useStore } from '../store'
import { bytes, dateShort, Empty, Icon, PageHead, Sheet, Skeleton, useDo, useLoad, type IconName } from '../ui'

const iconFor = (k: string, t: string): IconName => (t.startsWith('image/') ? 'image' : k === 'recording' || t.startsWith('video/') || t.startsWith('audio/') ? 'video' : 'file')

export function LibraryScreen() {
  const { me } = useStore()
  const lib = useLoad(() => api.library())
  const { busy, run } = useDo()
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const [sel, setSel] = useState<Media | null>(null)
  const [confirm, setConfirm] = useState(false)
  const tz = me.org.timezone

  const upload = async (files: FileList | null) => {
    if (!files?.length) return
    for (const file of Array.from(files)) {
      const kind = file.type.startsWith('video/') || file.type.startsWith('audio/') ? 'recording' : file.type.startsWith('image/') ? 'image' : 'file'
      await run(() => api.upload(file, file.name, kind), `Added ${file.name}`)
    }
    if (input.current) input.current.value = ''
    await lib.reload()
  }

  return (
    <>
      <PageHead eyebrow="Library" title="Files" />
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
          {lib.data.map((m) => (
            <button className="tile" key={m.id} onClick={() => { setSel(m); setConfirm(false) }}>
              <span className="thumb">{m.content_type.startsWith('image/') ? <img src={`/api/library/${m.id}/file`} alt="" loading="lazy" /> : <Icon name={iconFor(m.kind, m.content_type)} size={32} />}</span>
              <span className="meta"><span className="row-title clip">{m.title}</span><span className="faint">{bytes(m.size)} · {dateShort(m.created_at, tz)}</span></span>
            </button>
          ))}
        </div>
      )}
      {sel && (
        <Sheet title={sel.title} eyebrow={sel.kind} onClose={() => setSel(null)}>
          {sel.content_type.startsWith('image/') && <img src={`/api/library/${sel.id}/file`} alt={sel.title} style={{ width: '100%', borderRadius: 12 }} />}
          <p className="muted">{sel.content_type} · {bytes(sel.size)} · added {dateShort(sel.created_at, tz)}</p>
          <div className="cluster">
            <a className="btn primary" href={`/api/library/${sel.id}/file`}><Icon name="upload" size={18} />Download</a>
            {can(me, 'library.delete') && (confirm
              ? <><button className="btn danger" disabled={busy} onClick={async () => { if (await run(() => api.deleteMedia(sel.id), 'Deleted')) { setSel(null); await lib.reload() } }}>Yes, delete</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
              : <button className="btn danger" onClick={() => setConfirm(true)}>Delete</button>)}
          </div>
        </Sheet>
      )}
    </>
  )
}
