import { useEffect, useState } from 'react'
import './covers.css'
import { api } from '../api'
import { Icon } from '../ui'

export type CoverItem = { id: number; name: string }

/** Selection is local until Use image; uploading itself is an explicit library write. */
export function CoverPicker({ items, onCancel, onUse, canUpload = false }: { items: CoverItem[]; onCancel: () => void; onUse: (id: number) => Promise<void>; canUpload?: boolean }) {
  const [selected, setSelected] = useState<number | null>(null)
  const [added, setAdded] = useState<CoverItem[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.stopPropagation(); event.preventDefault(); if (!busy) onCancel() }
    }
    window.addEventListener('keydown', escape, true)
    return () => window.removeEventListener('keydown', escape, true)
  }, [onCancel, busy])
  const upload = async (file?: File) => {
    if (!file) return
    setBusy(true); setError('')
    try {
      const m = await api.upload(file, file.name, 'image')
      setAdded(a => [...a, { id: m.id, name: m.title }]); setSelected(m.id)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return <div className="cover-picker stack-s" role="group" aria-label="Choose image">
    <div className="pick-grid">{[...items, ...added].map(item => <button type="button" className="pick" key={item.id} aria-pressed={selected === item.id} disabled={busy} onClick={() => setSelected(item.id)}>
      <img src={`/api/library/${item.id}/file`} alt="" loading="lazy" /><span className="clip faint">{item.name}</span>
    </button>)}</div>
    {canUpload && <label className="btn sm cover-upload"><Icon name="upload" size={16} />Upload image<input type="file" accept="image/jpeg,image/png,image/webp,image/avif,image/bmp,image/tiff" disabled={busy} onChange={e => { void upload(e.target.files?.[0]); e.currentTarget.value = '' }} /></label>}
    {canUpload && <span className="faint" role="status">{busy ? "Preparing image…" : "Pictures are automatically fitted under 2 MB."}</span>}
    {error && <span className="bad-ink" role="alert">{error}</span>}
    <div className="cluster"><button type="button" className="btn primary sm" disabled={busy || selected === null} onClick={async () => {
      if (selected === null || busy) return
      setBusy(true); setError('')
      try { await onUse(selected) } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
    }}>Use image</button><button type="button" className="btn sm" disabled={busy} onClick={onCancel}>Cancel</button></div>
  </div>
}
