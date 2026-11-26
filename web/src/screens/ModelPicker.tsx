import { useEffect, useRef, useState } from 'react'
import { type ModelList, type TryBody, type TryResult } from '../api'
import { Field, Notice } from '../ui'

// A model drop-down filled from the service itself (with the key on the form, else the saved one), a built-in list when
// the service can't be asked, "Other (type it)" as the way out, and a Test connection button. Nothing here saves.
export function ModelPicker({ value, onChange, body, ready, listModels, test }: {
  value: string; onChange: (m: string) => void
  body: TryBody; ready: boolean  // `ready`: there is a key on the form or a saved one
  listModels: (b: TryBody) => Promise<ModelList>; test: (b: TryBody) => Promise<TryResult>
}) {
  const [list, setList] = useState<ModelList | null>(null)
  const [open, setOpen] = useState(false)
  const [q, setQ] = useState('')  // what the person typed to filter; empty shows every model
  const [res, setRes] = useState<TryResult | null>(null)
  const [busy, setBusy] = useState(false)
  const stamp = JSON.stringify([body.provider, body.base_url, body.api_key ? 'k' + body.api_key.length : '', ready])
  const seq = useRef(0)
  useEffect(() => {
    const n = ++seq.current
    const t = setTimeout(() => { listModels(body).then((l) => { if (n === seq.current) setList(l) }).catch(() => { if (n === seq.current) setList(null) }) }, 400)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stamp])
  const models = list?.models ?? []
  const shownModels = q ? models.filter((m) => m.toLowerCase().includes(q.toLowerCase())) : models
  const check = async () => {
    setBusy(true); setRes(null)
    try { const r = await test({ ...body, model: value }); setRes(r); if (r.ok) setList(await listModels(body)) } catch (e) { setRes({ ok: false, message: e instanceof Error ? e.message : 'The test failed.' }) } finally { setBusy(false) }
  }
  return (
    <>
      <Field label="Model">
        <div className="combo" style={{ position: 'relative' }}>
          <input className="input" role="combobox" aria-expanded={open} aria-autocomplete="list" autoComplete="off" value={open ? q || value : value}
            placeholder={models.length ? 'Choose or type a model…' : 'Type a model name'}
            onFocus={() => { setOpen(true); setQ('') }} onBlur={() => setTimeout(() => setOpen(false), 150)}
            onChange={(e) => { setRes(null); setQ(e.target.value); setOpen(true); onChange(e.target.value) }} />
          {open && shownModels.length > 0 && (
            <ul role="listbox" className="card" style={{ position: 'absolute', zIndex: 20, left: 0, right: 0, maxHeight: 240, overflowY: 'auto', margin: 0, padding: 4, listStyle: 'none' }}>
              {shownModels.map((m) => <li key={m} role="option" aria-selected={m === value} style={{ padding: '8px 10px', cursor: 'pointer', fontWeight: m === value ? 600 : 400 }}
                onMouseDown={(e) => { e.preventDefault(); setRes(null); onChange(m); setQ(''); setOpen(false) }}>{m}</li>)}
            </ul>
          )}
        </div>
      </Field>
      {list && <span className="faint">{list.live ? `${models.length} models from your account.` : list.note}</span>}
      <div className="cluster">
        <button type="button" className="btn" disabled={busy || !ready} onClick={() => void check()}>{busy ? 'Testing…' : 'Test connection'}</button>
        {!ready && <span className="faint">Type a key first.</span>}
      </div>
      {res && <Notice tone={res.ok ? 'ok' : 'bad'}>{res.message}</Notice>}
    </>
  )
}
