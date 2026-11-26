import { useEffect, useRef, useState } from 'react'
import { type ModelList, type TryBody, type TryResult } from '../api'
import { Field, Notice } from '../ui'

const OTHER = '__other__'

// A model drop-down filled from the service itself (with the key on the form, else the saved one), a built-in list when
// the service can't be asked, "Other (type it)" as the way out, and a Test connection button. Nothing here saves.
export function ModelPicker({ value, onChange, body, ready, listModels, test }: {
  value: string; onChange: (m: string) => void
  body: TryBody; ready: boolean  // `ready`: there is a key on the form or a saved one
  listModels: (b: TryBody) => Promise<ModelList>; test: (b: TryBody) => Promise<TryResult>
}) {
  const [list, setList] = useState<ModelList | null>(null)
  const [typing, setTyping] = useState(false)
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
  const known = models.includes(value)
  const other = typing || (!!value && !known && list !== null)
  const shown = other ? OTHER : value
  const check = async () => {
    setBusy(true); setRes(null)
    try { setRes(await test({ ...body, model: value })) } catch (e) { setRes({ ok: false, message: e instanceof Error ? e.message : 'The test failed.' }) } finally { setBusy(false) }
  }
  return (
    <>
      <Field label="Model">
        <select className="select" value={shown} onChange={(e) => { setRes(null); if (e.target.value === OTHER) { setTyping(true) } else { setTyping(false); onChange(e.target.value) } }}>
          {!value && !other && <option value="">Choose a model…</option>}
          {models.map((m) => <option key={m} value={m}>{m}</option>)}
          <option value={OTHER}>Other (type it)</option>
        </select>
      </Field>
      {other && <Field label="Model name"><input className="input" value={value} onChange={(e) => { setRes(null); onChange(e.target.value) }} autoComplete="off" /></Field>}
      {list && <span className="faint">{list.live ? `${models.length} models from your account.` : list.note}</span>}
      <div className="cluster">
        <button type="button" className="btn" disabled={busy || !ready} onClick={() => void check()}>{busy ? 'Testing…' : 'Test connection'}</button>
        {!ready && <span className="faint">Type a key first.</span>}
      </div>
      {res && <Notice tone={res.ok ? 'ok' : 'bad'}>{res.message}</Notice>}
    </>
  )
}
