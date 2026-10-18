import { useState } from 'react'
import { api, can, type Channel, type Provider } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, PageHead, Pill, Sheet, Skeleton, timeOf, useDo, useLoad, type Tone } from '../ui'

const TONE: Record<Channel['status'], Tone> = { connected: 'ok', error: 'bad', unchecked: 'warn' }
const LABEL: Record<Channel['status'], string> = { connected: 'Connected', error: 'Needs attention', unchecked: 'Not checked' }

export function ChannelsScreen() {
  const { me, channels, ready, refresh } = useStore()
  const providers = useLoad(() => api.providers())
  const [adding, setAdding] = useState(false)
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const label = (k: string) => providers.data?.find((p) => p.key === k)?.label ?? k
  const manage = can(me, 'channels.manage')
  return (
    <>
      <PageHead eyebrow="Channels" title="Where we post">
        {manage && <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add</button>}
      </PageHead>
      {!ready ? <Skeleton rows={2} /> : channels.length === 0 ? (
        <Empty icon="channels" title="No channels yet" action={manage ? <button className="btn primary" onClick={() => setAdding(true)}>Add a channel</button> : undefined}>
          Connect the church's pages here. Nothing is ever sent to a channel until its login has been checked.
        </Empty>
      ) : (
        <div className="list">
          {channels.map((c) => (
            <div className="row" key={c.id} style={{ alignItems: 'flex-start' }}>
              <Glyph name="channels" tone={TONE[c.status]} />
              <span className="row-main">
                <span className="row-title">{c.name}</span>
                <span className="muted">{label(c.provider)}{c.external_name && ` · ${c.external_name}`}</span>
                <span className="faint">{c.last_checked_at ? `Checked ${dateShort(c.last_checked_at, tz)}, ${timeOf(c.last_checked_at, tz)}` : 'Never checked'}</span>
                {c.last_error && <span className="notice bad" style={{ marginTop: 6 }}>{c.last_error}</span>}
              </span>
              <span className="stack-s" style={{ alignItems: 'flex-end' }}>
                <Pill tone={TONE[c.status]}>{LABEL[c.status]}</Pill>
                {manage && <button className="btn sm quiet" disabled={busy} onClick={() => void run(async () => { await api.checkChannel(c.id); await refresh() }, 'Login checked')}>Check login</button>}
              </span>
            </div>
          ))}
        </div>
      )}
      {adding && <AddSheet providers={providers.data ?? []} onClose={() => setAdding(false)} onAdded={async () => { await refresh(); setAdding(false) }} />}
    </>
  )
}

function AddSheet({ providers, onClose, onAdded }: { providers: Provider[]; onClose: () => void; onAdded: () => void }) {
  const [f, setF] = useState({ provider: providers[0]?.key ?? '', name: '', external_id: '', secrets: {} as Record<string, string> })
  const { busy, run } = useDo()
  return (
    <Sheet title="Add a channel" eyebrow="Channels" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.addChannel({ provider: f.provider, name: f.name, external_id: f.external_id, secrets: f.secrets }), 'Channel added. Check its login next.')) onAdded() }}>
        <Field label="Kind"><select className="select" value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value, secrets: {} })}>{providers.map((p) => <option key={p.key} value={p.key}>{p.label}{p.live ? ' · live' : ''}</option>)}</select></Field>
        <Field label="Name you'll recognize"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></Field>
        <Field label="Page or account ID"><input className="input" value={f.external_id} onChange={(e) => setF({ ...f, external_id: e.target.value })} /></Field>
        {(providers.find((p) => p.key === f.provider)?.fields ?? ['token']).map((k) => (
          <Field key={k} label={k.replace(/_/g, ' ')}>
            <input className="input" type="password" autoComplete="off" value={f.secrets[k] ?? ''} onChange={(e) => setF({ ...f, secrets: { ...f.secrets, [k]: e.target.value } })} />
          </Field>
        ))}
        <p className="faint">Logins and stream keys are sealed on the server and never shown again.</p>
        <button className="btn primary block" disabled={busy}>Add channel</button>
      </form>
    </Sheet>
  )
}
