import { useMemo, useRef, useState } from 'react'
import { api, type Media } from '../api'
import { Empty, Icon, Sheet } from '../ui'

/** Choose one picture from the library as the logo: a searchable grid in a sheet, with an upload on the spot.
 *  The choice is only made when "Use as logo" is pressed. */
export function LogoPicker({ images, current, canUpload, onClose, onUse }: {
  images: Media[]; current: number | null; canUpload: boolean; onClose: () => void; onUse: (m: Media) => void
}) {
  const [q, setQ] = useState('')
  const [added, setAdded] = useState<Media[]>([])
  const [picked, setPicked] = useState<Media | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const all = [...added, ...images.filter((m) => !added.some((a) => a.id === m.id))]
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase()
    return t ? all.filter((m) => `${m.title} ${m.filename} ${m.alt ?? ''}`.toLowerCase().includes(t)) : all
  }, [all, q])
  const upload = async (f?: File) => {
    if (!f) return
    if (!f.type.startsWith('image/')) { setError('Choose a picture file (PNG, JPEG, WebP or SVG).'); return }
    setBusy(true); setError('')
    try {
      const m = await api.upload(f, f.name, 'image')
      setAdded((a) => [m, ...a]); setPicked(m)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return (
    <Sheet title="Choose logo" eyebrow="Brand kit" onClose={onClose}>
      <div className="stack">
        <input className="input" type="search" placeholder="Search your pictures" aria-label="Search pictures" value={q} onChange={(e) => setQ(e.target.value)} />
        {shown.length === 0
          ? <Empty icon="image" title={all.length ? 'No picture matches' : 'No pictures yet'}>{all.length ? 'Try another word.' : 'Upload your logo to start.'}</Empty>
          : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(6.5rem, 1fr))', gap: '.6rem', maxHeight: '45vh', overflow: 'auto' }}>
            {shown.map((m) => (
              <button key={m.id} type="button" className="tile" aria-pressed={picked?.id === m.id} title={m.title} onClick={() => setPicked(m)}
                style={{ outline: picked?.id === m.id ? '3px solid var(--brand)' : m.id === current ? '2px dashed var(--brand)' : 'none', padding: '.3rem', textAlign: 'left' }}>
                <img src={`/api/library/${m.id}/file?inline=true`} alt={m.alt || m.title} loading="lazy" style={{ width: '100%', aspectRatio: '1', objectFit: 'contain', background: '#fff', borderRadius: 6 }} />
                <span className="faint" style={{ display: 'block', fontSize: '.75rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{m.id === current ? 'Current · ' : ''}{m.title}</span>
              </button>
            ))}
          </div>}
        {error && <span className="bad-ink" role="alert">{error}</span>}
        <div className="cluster">
          <button type="button" className="btn primary" disabled={!picked || busy} onClick={() => picked && onUse(picked)}>Use as logo</button>
          {canUpload && <>
            <button type="button" className="btn" disabled={busy} onClick={() => file.current?.click()}><Icon name="upload" size={16} />{busy ? 'Uploading…' : 'Upload a new picture'}</button>
            <input ref={file} type="file" accept="image/*" hidden onChange={(e) => { void upload(e.target.files?.[0]); e.currentTarget.value = '' }} />
          </>}
          <button type="button" className="btn quiet" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </Sheet>
  )
}
