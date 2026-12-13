import { useState } from 'react'
import { api, can, expiringSoon, expiryWords, type Channel, type ChannelUsage, type ConnectApps, type Provider } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, PlatformMark, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, timeOf, useDo, useLoad, useToast, type Tone } from '../ui'

const TONE: Record<Channel['status'], Tone> = { connected: 'ok', error: 'bad', unchecked: 'warn', removed: '' }
const LABEL: Record<Channel['status'], string> = { connected: 'Connected', error: 'Needs attention', unchecked: 'Not checked', removed: 'Removed' }

export function ChannelsScreen() {
  const { me, channels: all, ready, refresh } = useStore()
  const channels = all.filter((c) => !c.removed)
  const providers = useLoad(() => api.providers())
  const [adding, setAdding] = useState(false)
  const [openId, setOpenId] = useState<number | null>(null)
  const tz = me.org.timezone
  const label = (k: string) => providers.data?.find((p) => p.key === k)?.label ?? k
  const manage = can(me, 'channels.manage')
  return (
    <>
      <PageHead title="Channels and website player" lede="The church's YouTube, Facebook and Instagram logins. Nothing is ever sent to a channel until its login has been checked.">
        {manage && <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add</button>}
      </PageHead>
      {!ready ? <Skeleton rows={2} /> : channels.length === 0 ? (
        <Empty icon="channels" title="No channels connected" action={manage ? <button className="btn primary" onClick={() => setAdding(true)}>Add a channel</button> : undefined}>
          Start with the church's YouTube channel or Facebook Page. Sign in once and urPost checks the login before anything goes out.
        </Empty>
      ) : (
        <div className="list">
          {channels.map((c) => {
            const inner = <>
              <PlatformMark provider={c.provider} size={40} />
              <span className="row-main">
                <span className="row-title">{c.name}</span>
                <span className="muted">{label(c.provider)}{c.external_name && c.external_name !== c.name && ` · ${c.external_name}`}</span>
                <span className="faint">{c.last_checked_at ? `Checked ${dateShort(c.last_checked_at, tz)}, ${timeOf(c.last_checked_at, tz)}` : 'Never checked'}</span>
                {c.last_error && <span className="notice bad" style={{ marginTop: 6 }}>{c.last_error}</span>}
                {c.status !== 'error' && <Expiry c={c} tz={tz} />}
              </span>
              <Pill tone={TONE[c.status]}>{LABEL[c.status]}</Pill>
              {manage && <Icon name="chevron" size={18} />}
            </>
            return manage
              ? <button className="row" key={c.id} style={{ alignItems: 'flex-start' }} aria-label={`Manage ${c.name}`} onClick={() => setOpenId(c.id)}>{inner}</button>
              : <div className="row" key={c.id} style={{ alignItems: 'flex-start' }}>{inner}</div>
          })}
        </div>
      )}
      <WebsitePlayer canManage={manage} />
      {adding && <ConnectSheet providers={providers.data ?? []} onClose={() => setAdding(false)} onAdded={async () => { await refresh(); setAdding(false) }} />}
      {openId !== null && channels.some((c) => c.id === openId) && (
        <ChannelSheet c={channels.find((c) => c.id === openId)!} provider={providers.data?.find((p) => p.key === channels.find((c) => c.id === openId)!.provider)}
          onClose={() => setOpenId(null)} />
      )}
    </>
  )
}

type Step = 'choose' | 'youtube' | 'facebook' | 'manual' | 'wordpress'

/** First choice: sign in (the usual way) or paste a key by hand (stream keys, tokens you already hold). */
function ConnectSheet({ providers, onClose, onAdded }: { providers: Provider[]; onClose: () => void; onAdded: () => void }) {
  const [step, setStep] = useState<Step>('choose')
  if (step === 'wordpress') return <AddSheet providers={providers.filter(p => p.key === 'wordpress')} onClose={onClose} onAdded={onAdded} />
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
        {providers.some(p => p.key === 'wordpress') && <button className="row" onClick={() => setStep('wordpress')}>
          <Glyph name="content" />
          <span className="row-main"><span className="row-title">Website (WordPress)</span><span className="muted">Send approved articles as drafts. An Owner or Admin can choose public delivery.</span></span>
          <Icon name="chevron" size={18} />
        </button>}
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
  const [forget, setForget] = useState(false)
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
            <div className="cluster" style={{ justifyContent: 'center' }}>
              <button className="btn quiet" onClick={() => setEdit(true)}>Change app details</button>
              {forget
                ? <><button className="btn danger" disabled={busy} onClick={() => void run(async () => { await api.removeApp(provider === 'youtube' ? 'google' : 'facebook'); setForget(false); await apps.reload() }, 'App details removed')}>Yes, remove them</button>
                  <button className="btn" onClick={() => setForget(false)}>Keep</button></>
                : <button className="btn quiet danger" onClick={() => setForget(true)}>Remove app details</button>}
            </div>
            {forget && <p className="faint">Channels already connected keep working: each has its own login. Connecting another one by sign-in will ask for the app details again.</p>}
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

const loginLabel = (k: string) => ({ site_url: 'Site address (https://…)', username: 'WordPress username', app_password: 'Application password' } as Record<string, string>)[k] ?? k.replace(/_/g, ' ')
const loginType = (k: string) => k === 'site_url' ? 'url' : k === 'username' ? 'text' : 'password'

function AddSheet({ providers, onClose, onAdded }: { providers: Provider[]; onClose: () => void; onAdded: () => void }) {
  const [f, setF] = useState({ provider: providers[0]?.key ?? '', name: providers[0]?.key === 'wordpress' ? 'Church website' : '', external_id: '', secrets: {} as Record<string, string> })
  const { busy, run } = useDo()
  return (
    <Sheet title="Add a channel" eyebrow="Channels" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.addChannel({ provider: f.provider, name: f.name, external_id: f.external_id, secrets: f.secrets }), 'Channel added. Check its login next.')) onAdded() }}>
        <Field label="Kind"><select className="select" value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value, secrets: {} })}>{providers.map((p) => <option key={p.key} value={p.key}>{p.label}{p.live ? ' · live' : ''}</option>)}</select></Field>
        <Field label="Name you'll recognize"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required /></Field>
        {f.provider === 'wordpress' ? <Notice>In WordPress, open Users → Profile → Application Passwords. Create a dedicated password for urPost. Use your site address without /wp-admin.</Notice> : <Field label="Page or account ID"><input className="input" value={f.external_id} onChange={(e) => setF({ ...f, external_id: e.target.value })} /></Field>}
        {(providers.find((p) => p.key === f.provider)?.fields ?? ['token']).map((k) => (
          <Field key={k} label={loginLabel(k)}>
            <input className="input" type={loginType(k)} autoComplete="off" required={['username','site_url','app_password'].includes(k)} value={f.secrets[k] ?? ''} onChange={(e) => setF({ ...f, secrets: { ...f.secrets, [k]: e.target.value } })} />
          </Field>
        ))}
        <p className="faint">Logins and stream keys are sealed on the server and never shown again.</p>
        <button className="btn primary block" disabled={busy}>Add channel</button>
      </form>
    </Sheet>
  )
}

const SIGNS_IN: Record<string, 'youtube' | 'facebook'> = { youtube: 'youtube', facebook: 'facebook' }
const WHERE: Record<string, string> = { youtube: 'your Google account’s third-party access page', facebook: 'Facebook’s Business Integrations settings', instagram: 'Facebook’s Business Integrations settings' }

/** One channel: rename it, give it a new login, or remove it. Removing warns about what is still scheduled to it. */
function ChannelSheet({ c, provider, onClose }: { c: Channel; provider?: Provider; onClose: () => void }) {
  const { me, refresh } = useStore()
  const tz = me.org.timezone
  const { busy, run } = useDo()
  const [name, setName] = useState(c.name)
  const [mode, setMode] = useState<'view' | 'login' | 'signin' | 'remove'>('view')
  const [secrets, setSecrets] = useState<Record<string, string>>({})
  const [usage, setUsage] = useState<ChannelUsage | null>(null)
  if (mode === 'signin' && SIGNS_IN[c.provider]) return <SignInSheet provider={SIGNS_IN[c.provider]} onBack={() => setMode('view')} onClose={onClose} />
  const fields = provider?.fields ?? ['token']
  const askRemove = async () => {
    const u = await run(() => api.channelUsage(c.id))
    if (u) { setUsage(u); setMode('remove') }
  }
  const changed = usage?.upcoming.filter((u) => !u.only_channel) ?? []
  const cancelled = usage?.upcoming.filter((u) => u.only_channel) ?? []
  return (
    <Sheet title={c.name} eyebrow={provider?.label ?? c.provider} onClose={onClose}>
      <div className="cluster">
        <Pill tone={TONE[c.status]}>{LABEL[c.status]}</Pill>
        {c.external_name && <span className="faint">{c.external_name}</span>}
      </div>
      {c.status !== 'error' && <Expiry c={c} tz={me.org.timezone} sheet />}
      {mode !== 'remove' && <>
        <form className="stack-s" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.editChannel(c.id, { name: name.trim() }), 'Name saved')) await refresh() }}>
          <Field label="Name you'll recognize">
            <span className="cluster">
              <input className="input" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} style={{ flex: 1, minWidth: 0 }} />
              <button className="btn" disabled={busy || !name.trim() || name.trim() === c.name}>Save</button>
            </span>
          </Field>
          <span className="faint">Only urPost shows this name. Nothing changes on {provider?.label ?? 'the platform'}.</span>
        </form>
        <div className="stack-s">
          <p className="eyebrow">Login</p>
          {mode === 'login' ? (
            <form className="stack-s" onSubmit={async (e) => {
              e.preventDefault()
              if (await run(() => api.editChannel(c.id, { secrets }), 'New login saved. Checking it…')) {
                await run(() => api.checkChannel(c.id)); await refresh(); setSecrets({}); setMode('view')
              }
            }}>
              {fields.map((k) => (
                <Field key={k} label={loginLabel(k)}>
                  <input className="input" type={loginType(k)} autoComplete="off" required={['username','site_url','app_password'].includes(k)} value={secrets[k] ?? ''} onChange={(e) => setSecrets({ ...secrets, [k]: e.target.value })} />
                </Field>
              ))}
              <p className="faint">The new login replaces the old one and is checked straight away. It must point at the same account; a different one is refused.</p>
              <div className="cluster">
                <button className="btn primary" disabled={busy || !Object.values(secrets).some((v) => v.trim())}>Save new login</button>
                <button type="button" className="btn" onClick={() => { setSecrets({}); setMode('view') }}>Cancel</button>
              </div>
            </form>
          ) : (
            <div className="cluster">
              {SIGNS_IN[c.provider] && <button className="btn" onClick={() => setMode('signin')}>Sign in again</button>}
              <button className={SIGNS_IN[c.provider] ? 'btn quiet' : 'btn'} onClick={() => setMode('login')}>Paste a new {fields.length > 1 ? 'login' : fields[0].replace(/_/g, ' ')}</button>
              <button className="btn quiet" disabled={busy} onClick={() => void run(async () => { await api.checkChannel(c.id); await refresh() }, 'Login checked')}>Check login</button>
            </div>
          )}
          {c.last_checked_at && <span className="faint">Last checked {dateShort(c.last_checked_at, tz)}, {timeOf(c.last_checked_at, tz)}</span>}
        </div>
        <div className="danger-zone stack-s">
          <p className="eyebrow">Remove</p>
          <p className="muted">Disconnects this channel from urPost and erases its login here. What was already posted stays on {provider?.label ?? 'the platform'}.</p>
          <div><button className="btn danger" disabled={busy} onClick={() => void askRemove()}><Icon name="x" size={18} />Remove channel</button></div>
        </div>
      </>}
      {mode === 'remove' && usage && (
        <div className="stack">
          {usage.busy ? <Notice tone="bad">{usage.busy}.</Notice> : (
            <>
              <p className="body-text">Remove <strong>{c.name}</strong>?</p>
              {usage.upcoming.length === 0
                ? <Notice tone="ok">Nothing scheduled is going to this channel.</Notice>
                : <Notice tone="warn">{usage.upcoming.length} scheduled {usage.upcoming.length === 1 ? 'item goes' : 'items go'} to this channel. They'll change like this:</Notice>}
              {changed.length > 0 && <div className="stack-s">
                <span className="eyebrow">Still goes out, without this channel</span>
                <div className="list">{changed.map((u) => <UsageRow key={u.id} u={u} tz={tz} />)}</div>
              </div>}
              {cancelled.length > 0 && <div className="stack-s">
                <span className="eyebrow">Cancelled: this was its only channel</span>
                <div className="list">{cancelled.map((u) => <UsageRow key={u.id} u={u} tz={tz} />)}</div>
              </div>}
              <ul className="muted bullets">
                <li>Its login is erased from urPost straight away.</li>
                <li>Receipts of what was already sent keep its name.</li>
                <li>Posts and videos on {provider?.label ?? 'the platform'} stay where they are.</li>
                {WHERE[c.provider] && <li>To also take urPost's access away on the platform, remove it in {WHERE[c.provider]}.</li>}
                <li>You can connect it again any time.</li>
              </ul>
            </>
          )}
          <div className="cluster">
            {!usage.busy && <button className="btn danger" disabled={busy} onClick={async () => {
              const r = await run(() => api.removeChannel(c.id), `${c.name} removed`)
              if (r) { await refresh(); onClose() }
            }}>Yes, remove {c.name}</button>}
            <button className="btn" onClick={() => setMode('view')}>{usage.busy ? 'Back' : 'Keep it'}</button>
          </div>
        </div>
      )}
    </Sheet>
  )
}

function UsageRow({ u, tz }: { u: ChannelUsage['upcoming'][number]; tz: string }) {
  return (
    <div className="row compact">
      <Glyph name={u.live ? 'video' : 'calendar'} tone={u.only_channel ? 'bad' : ''} />
      <span className="row-main"><span className="row-title">{u.title}</span><span className="faint">{dateShort(u.scheduled_at, tz)}, {timeOf(u.scheduled_at, tz)}{u.live ? ' · live' : ''}{u.status === 'held' ? ' · held' : ''}</span></span>
    </div>
  )
}

/** The copy-paste player for the church's own website. Public, read-only, shows only Public broadcasts. */
function WebsitePlayer({ canManage }: { canManage: boolean }) {
  const player = useLoad(() => api.player())
  const { busy, run } = useDo()
  const toast = useToast()
  const [slug, setSlug] = useState('')
  const info = player.data
  if (!info || (!info.enabled && !canManage)) return null
  const copy = async (text: string, what: string) => {
    try { await navigator.clipboard.writeText(text); toast(`${what} copied`) } catch { toast('Select it and copy by hand', 'bad') }
  }
  return (
    <Section title="Website player">
    <section className="card pad stack" aria-label="Website player">
      <div className="stack-s">
        <h2 className="h-card">Show our services on the church website</h2>
        <p className="muted" style={{ margin: 0 }}>Paste one line into your site, the way you would a YouTube video. It shows the service that is on air, or a countdown to the next Public one, and switches by itself. Nothing private is shown.</p>
      </div>
      {info.enabled && info.snippet ? (
        <>
          <textarea className="textarea code" readOnly rows={4} value={info.snippet} onFocus={(e) => e.currentTarget.select()} aria-label="Embed code" />
          <div className="cluster" style={{ flexWrap: 'wrap' }}>
            <button className="btn primary" onClick={() => void copy(info.snippet!, 'Embed code')}>Copy embed code</button>
            <a className="btn" href={info.watch_url} target="_blank" rel="noreferrer">Open the player</a>
            {canManage && <button className="btn quiet" disabled={busy} onClick={async () => { if (await run(() => api.setPlayer(false), 'Website player turned off')) await player.reload() }}>Turn off</button>}
          </div>
          <details>
            <summary className="muted">Using the WordPress Vector Site Kit?</summary>
            <p className="muted">In the Latest Video widget choose Live source "urPost hub", set the hub address to <code>{info.hub_address}</code> and the channel name to <code>{info.slug}</code>.</p>
          </details>
        </>
      ) : (
        <form className="field-row end" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.setPlayer(true, slug.trim() || undefined), 'Website player is on')) await player.reload() }}>
          <Field label="Name in the address"><input className="input" value={slug} placeholder={info.default_slug} onChange={(e) => setSlug(e.target.value)} /></Field>
          <button className="btn primary" disabled={busy}>Turn on</button>
        </form>
      )}
    </section>
    </Section>
  )
}

const EXPIRY_KIND: Record<string, string> = {
  data_access: "Facebook asks for a fresh sign-in every 90 days. Sign in again before then and nothing stops.",
  google_testing: "Your Google app is in Testing mode, so Google ends its logins after 7 days. Publishing the app in Google Cloud (OAuth consent screen › Publish) stops that.",
  login: 'The platform set this end date for the login.',
}

/** "Login expires in N days": amber within two weeks, a quiet date further out, nothing when it doesn't expire. */
function Expiry({ c, tz, sheet = false }: { c: Channel; tz: string; sheet?: boolean }) {
  const words = expiryWords(c)
  if (!words || !c.login_expires_at) return null
  if (!expiringSoon(c)) return sheet ? <p className="faint">Login good until {dateShort(c.login_expires_at, tz)}. {EXPIRY_KIND[c.login_expiry_kind ?? 'login']}</p> : null
  return sheet
    ? <Notice tone="warn"><strong>{words}</strong> ({dateShort(c.login_expires_at, tz)}). {EXPIRY_KIND[c.login_expiry_kind ?? 'login']} Use Sign in again below.</Notice>
    : <span className="notice warn expiry-note" style={{ marginTop: 6 }}><Icon name="clock" size={15} />{words}. Sign in again to keep it working.</span>
}
