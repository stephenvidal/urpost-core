import { useCallback, useEffect, useRef, useState } from 'react'
import { api, can, type Me, type Media } from '../api'
import { Card, Err, useAction, when } from '../ui'

const size = (n: number) => (n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`)

export function LibraryScreen({ me }: { me: Me }) {
  const [items, setItems] = useState<Media[] | null>(null)
  const { busy, error, run } = useAction()
  const input = useRef<HTMLInputElement>(null)
  const load = useCallback(async () => setItems(await api.library()), [])
  useEffect(() => { void run(load) }, [run, load])

  const pick = async (file?: File) => {
    if (!file) return
    const kind = file.type.startsWith('video/') || file.type.startsWith('audio/') ? 'recording' : file.type.startsWith('image/') ? 'image' : 'file'
    await run(async () => { await api.upload(file, file.name, kind); await load() })
    if (input.current) input.current.value = ''
  }

  return (
    <>
      <h1>Library</h1>
      <Err text={error} />
      {can(me, 'library.write') && (
        <div className="card">
          <input ref={input} type="file" onChange={(e) => void pick(e.target.files?.[0])} disabled={busy} aria-label="Add a file" />
        </div>
      )}
      <Card>
        {items === null ? <p className="muted">Loading…</p> : items.length === 0 ? <p className="muted">No files yet.</p> :
          items.map((m) => (
            <div className="item" key={m.id}>
              <h3>{m.title}</h3>
              <div className="muted">{m.kind} · {size(m.size)} · {when(m.created_at)}</div>
              <div className="row">
                <a href={`/api/library/${m.id}/file`}>Download</a>
                {can(me, 'library.delete') && (
                  <button className="danger" onClick={() => { if (confirm(`Delete ${m.title}?`)) void run(async () => { await api.deleteMedia(m.id); await load() }) }}>Delete</button>
                )}
              </div>
            </div>
          ))}
      </Card>
    </>
  )
}
