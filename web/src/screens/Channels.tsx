import { useCallback, useEffect, useState } from 'react'
import { api, can, type Channel, type Me } from '../api'
import { Badge, Card, Err, Field, useAction, when } from '../ui'

export function ChannelsScreen({ me }: { me: Me }) {
  const [channels, setChannels] = useState<Channel[] | null>(null)
  const [providers, setProviders] = useState<{ key: string; label: string }[]>([])
  const [f, setF] = useState({ provider: '', name: '', external_id: '', token: '' })
  const { busy, error, run } = useAction()
  const load = useCallback(async () => {
    const [c, p] = await Promise.all([api.channels(), api.providers()])
    setChannels(c); setProviders(p)
    setF((cur) => (cur.provider ? cur : { ...cur, provider: p[0]?.key ?? '' }))
  }, [])
  useEffect(() => { void run(load) }, [run, load])
  const label = (k: string) => providers.find((p) => p.key === k)?.label ?? k
  return (
    <>
      <h1>Channels</h1>
      <Err text={error} />
      {can(me, 'channels.manage') && (
        <Card title="Add a channel">
          <form onSubmit={async (e) => {
            e.preventDefault()
            const ok = await run(async () => { await api.addChannel(f); await load(); return true })
            if (ok) setF({ ...f, name: '', external_id: '', token: '' })
          }}>
            <Field label="Kind"><select value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value })}>
              {providers.map((p) => <option key={p.key} value={p.key}>{p.label}</option>)}</select></Field>
            <Field label="Name you'll recognize"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></Field>
            <Field label="Page or account ID (from the platform)"><input value={f.external_id} onChange={(e) => setF({ ...f, external_id: e.target.value })} /></Field>
            <Field label="Access token (kept on the server, never shown again)">
              <input type="password" value={f.token} onChange={(e) => setF({ ...f, token: e.target.value })} autoComplete="off" /></Field>
            <button className="primary" disabled={busy}>Add</button>
          </form>
        </Card>
      )}
      <Card>
        {channels === null ? <p className="muted">Loading…</p> : channels.length === 0 ? <p className="muted">No channels yet.</p> :
          channels.map((c) => (
            <div className="item" key={c.id}>
              <div className="row" style={{ justifyContent: 'space-between' }}>
                <h3>{c.name}</h3>
                <Badge tone={c.status === 'connected' ? 'ok' : c.status === 'error' ? 'warn' : 'muted'}>{c.status}</Badge></div>
              <div className="muted">{label(c.provider)}{c.external_name && ` · ${c.external_name}`}{c.last_checked_at && ` · checked ${when(c.last_checked_at)}`}</div>
              {c.last_error && <p className="err">{c.last_error}</p>}
              {can(me, 'channels.manage') && <button disabled={busy} onClick={() => void run(async () => { await api.checkChannel(c.id); await load() })}>Check login</button>}
            </div>))}
      </Card>
    </>
  )
}
