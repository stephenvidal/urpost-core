import { useState } from 'react'
import { api, can, type Channel, type ConnectApps, type Provider } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Sheet, Skeleton, timeOf, useDo, useLoad, type Tone } from '../ui'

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
      {adding && <ConnectSheet providers={providers.data ?? []} onClose={() => setAdding(false)} onAdded={async () => { await refresh(); setAdding(false) }} />}
    </>
  )
}

type Step = 'choose' | 'youtube' | 'facebook' | 'manual'

/** First choice: sign in (the usual way) or paste a key by hand (stream keys, tokens you already hold). */
function ConnectSheet({ providers, onClose, onAdded }: { providers: Provider[]; onClose: () => void; onAdded: () => void }) {
  const [step, setStep] = useState<Step>('choose')
  if (step === 'manual') return <AddSheet providers={providers} onClose={onClose} onAdded={onAdded} />
  if (step !== 'choose') return <SignInSheet provider={step} onBack={() => setStep('choose')} onClose={onClose} />
  return (
    <Sheet title="Connect a channel" eyebrow="Channels" onClose={onClose}>
      <div className="list">
        <button className="row" onClick={() => setStep('youtube')}>
          <Glyph name="video" tone="bad" />
          <span className="row-main"><span className="row-title">YouTube</span><span className="muted">Sign in with Google. Takes posts and live broadcasts.</span></span>
          <Icon name="chevron" size={18} />
        </button>
        <button className="row" onClick={() => setStep('facebook')}>
          <Glyph name="channels" tone="ok" />
          <span className="row-main"><span className="row-title">Facebook Page</span><span className="muted">Sign in with Facebook and pick the Page.</span></span>
          <Icon name="chevron" size={18} />
        </button>
        <button className="row" onClick={() => setStep('manual')}>
          <Glyph name="link" />
          <span className="row-main"><span className="row-title">Paste a key or token</span><span className="muted">A stream key, or a token you already have.</span></span>
          <Icon name="chevron" size={18} />
        </button>
      </div>
    </Sheet>
  )
}

const SIGN_IN = {
  youtube: {
    title: 'Connect YouTube', who: 'Google', idLabel: 'Client ID', secretLabel: 'Client secret',
    steps: 'In Google Cloud Console, make an OAuth client for a web app, turn on the YouTube Data API, and add the redirect address below.',
  },
  facebook: {
    title: 'Connect a Facebook Page', who: 'Facebook', idLabel: 'App ID', secretLabel: 'App secret',
    steps: 'In Meta for Developers, make an app with Facebook Login, and add the redirect address below as a valid OAuth redirect.',
  },
} as const

function SignInSheet({ provider, onBack, onClose }: { provider: 'youtube' | 'facebook'; onBack: () => void; onClose: () => void }) {
  const t = SIGN_IN[provider]
  const apps = useLoad(() => api.connectApps())
  const [edit, setEdit] = useState(false)
  const [f, setF] = useState({ id: '', secret: '' })
  const { busy, run } = useDo()
  const [copied, setCopied] = useState(false)
  if (!apps.data) return <Sheet title={t.title} eyebrow="Channels" onClose={onClose}><Skeleton rows={2} /></Sheet>
  const app: ConnectApps['google'] | ConnectApps['facebook'] = provider === 'youtube' ? apps.data.google : apps.data.facebook
  const uri = provider === 'youtube' ? apps.data.redirect_uris.google : apps.data.redirect_uris.facebook
  const savedId = provider === 'youtube' ? apps.data.google.client_id : apps.data.facebook.app_id
  const setup = !app.configured || edit
  const go = async () => {
    const r = await api.startConnect(provider)
    window.location.href = r.url
  }
  const copy = async () => {
    try { await navigator.clipboard.writeText(uri); setCopied(true); window.setTimeout(() => setCopied(false), 1500) } catch { /* shown on screen to copy by hand */ }
  }
  return (
    <Sheet title={t.title} eyebrow="Channels" onClose={onClose}>
      <div className="stack">
        {setup ? (
          <form className="stack" onSubmit={async (e) => {
            e.preventDefault()
            await run(async () => {
              if (provider === 'youtube') await api.setGoogleApp({ client_id: f.id, client_secret: f.secret })
              else await api.setFacebookApp({ app_id: f.id, app_secret: f.secret })
              await go()
            })
          }}>
            <p className="muted">{t.steps} You do this once; other channels reuse it.</p>
            <Field label="Redirect address">
              <span className="cluster">
                <input className="input" readOnly value={uri} onFocus={(e) => e.currentTarget.select()} style={{ flex: 1, minWidth: 0 }} />
                <button type="button" className="btn sm" onClick={() => void copy()}>{copied ? 'Copied' : 'Copy'}</button>
              </span>
            </Field>
            <Field label={t.idLabel}><input className="input" value={f.id} onChange={(e) => setF({ ...f, id: e.target.value })} required autoComplete="off" /></Field>
            <Field label={t.secretLabel}><input className="input" type="password" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} required autoComplete="off" /></Field>
            <p className="faint">The secret is sealed on the server and never shown again.</p>
            <button className="btn primary block" disabled={busy}>Save and continue to {t.who}</button>
          </form>
        ) : (
          <>
            <Notice tone="ok">Your {t.who} app is set up{savedId ? ` (${savedId})` : ''}. You'll sign in on {t.who} and come straight back here.</Notice>
            <button className="btn primary block" disabled={busy} onClick={() => void run(go)}>Continue to {t.who}</button>
            <button className="btn quiet block" onClick={() => setEdit(true)}>Change app details</button>
          </>
        )}
        <button className="btn quiet block" onClick={onBack}>Back</button>
      </div>
    </Sheet>
  )
}

/** Opens when Facebook sign-in found more than one Page (the callback sends the person back with a nonce). */
export function PagePickSheet({ nonce, onClose, onDone }: { nonce: string; onClose: () => void; onDone: () => void }) {
  const pages = useLoad(() => api.pendingPages(nonce))
  const { busy, run } = useDo()
  return (
    <Sheet title="Which Page?" eyebrow="Facebook" onClose={onClose}>
      {!pages.data ? <Skeleton rows={2} /> : (
        <div className="list">
          {pages.data.pages.map((p) => (
            <button key={p.id} className="row" disabled={busy} onClick={async () => { if (await run(() => api.pickPage(nonce, p.id), `${p.name} connected`)) onDone() }}>
              <Glyph name="channels" tone="ok" />
              <span className="row-main"><span className="row-title">{p.name}</span></span>
              <Icon name="chevron" size={18} />
            </button>
          ))}
        </div>
      )}
    </Sheet>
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
