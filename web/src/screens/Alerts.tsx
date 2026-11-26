import { useState } from 'react'
import { api, can, type AlertKind, type AlertRow, type AlertSettings, type AlertSettingsIn, type TelegramChat } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, timeOf, useDo, useLoad, useToast, type Tone } from '../ui'

const KINDS: { key: AlertKind; label: string; hint: string }[] = [
  { key: 'problem', label: 'Problems', hint: 'A stream drops and comes back, a destination can\'t start, a broadcast needs a decision, a pre-flight check fails, a post doesn\'t go out.' },
  { key: 'update', label: 'Updates', hint: 'Live now, finished, ready to go an hour before, posted.' },
]
const OUTLET_LABEL: Record<string, string> = { telegram: 'Telegram', email: 'Email' }

/** The settings as a save would send them, keeping the saved token and password. */
function asInput(s: AlertSettings): AlertSettingsIn {
  const { has_token: _t, ready: _r, ...tg } = s.telegram
  const { has_password: _p, ready: _e, ...em } = s.email
  return { kinds: { ...s.kinds }, telegram: { ...tg, token: null }, email: { ...em, password: null } }
}

export function AlertsScreen() {
  const { me, go } = useStore()
  const settings = useLoad(() => api.alertSettings())
  const recent = useLoad(() => api.alerts())
  const [sheet, setSheet] = useState<'telegram' | 'email' | null>(null)
  const { busy, run } = useDo()
  const toast = useToast()
  const tz = me.org.timezone
  const edit = can(me, 'alerts.manage')
  const s = settings.data
  const anyReady = !!s && (s.telegram.ready || s.email.ready)

  const save = async (b: AlertSettingsIn, done?: string) => {
    const r = await run(() => api.saveAlertSettings(b), done)
    if (r) await settings.reload()
    return !!r
  }
  const test = async (samples: boolean) => {
    const r = await run(() => api.testAlert({ samples }))
    if (!r) return
    const bad = Object.entries(r.results).filter(([, v]) => v !== 'sent')
    if (bad.length) toast(bad.map(([k, v]) => `${OUTLET_LABEL[k]}: ${v.replace(/^failed: /, '')}`).join(' · '), 'bad')
    else toast(samples ? 'Sample alerts sent' : `Test sent to ${Object.keys(r.results).map((k) => OUTLET_LABEL[k]).join(' and ')}`)
  }

  return (
    <>
      <PageHead eyebrow="Alerts" title="Who hears when something goes wrong" />
      <p className="muted" style={{ marginBottom: 16, maxWidth: '62ch' }}>
        During a broadcast nobody has to watch the screen. If a stream drops, can't start or needs a decision, a message goes straight to your phone, and another when it's back on air.
      </p>
      <Section title="Where alerts go">
        {s === null ? <Skeleton rows={2} /> : (
          <div className="list">
            <OutletRow icon="send" name="Telegram" on={s.telegram.enabled} ready={s.telegram.ready} edit={edit} onOpen={() => setSheet('telegram')}
              detail={s.telegram.ready ? `To ${s.telegram.chat_name || `chat ${s.telegram.chat_id}`}` : !s.telegram.has_token ? 'Free and instant. Best for the team\'s phones.' : 'Pick the chat that gets alerts'} />
            <OutletRow icon="mail" name="Email" on={s.email.enabled} ready={s.email.ready} edit={edit} onOpen={() => setSheet('email')}
              detail={s.email.ready ? `To ${s.email.to.join(', ')}` : 'Through your own mail server (Gmail works with an app password).'} />
          </div>
        )}
      </Section>
      {edit && <OutsideCheck />}
      <Section title="What to send">
        {s === null ? <Skeleton rows={2} /> : (
          <div className="stack-s">
            <div className="list">
            {KINDS.map((k) => (
              <label key={k.key} className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
                <input type="checkbox" style={{ width: 20, height: 20, marginTop: 2, accentColor: 'var(--brand)' }} checked={s.kinds[k.key]} disabled={!edit || busy}
                  onChange={(e) => { const b = asInput(s); b.kinds[k.key] = e.target.checked; void save(b, e.target.checked ? `${k.label} turned on` : `${k.label} turned off`) }} />
                <span className="row-main"><span className="row-title">{k.label}</span><span className="faint">{k.hint}</span></span>
              </label>
            ))}
            </div>
            {!s.kinds.problem && <Notice tone="warn">Problems are off, so nobody will hear about a dropped stream.</Notice>}
          </div>
        )}
        {edit && (
          <div className="cluster" style={{ flexWrap: 'wrap', marginTop: 14 }}>
            <button className="btn" disabled={busy || !anyReady} onClick={() => void test(false)}><Icon name="send" size={18} />Send a test</button>
            <button className="btn quiet" disabled={busy || !anyReady} onClick={() => void test(true)}>Send sample broadcast alerts</button>
          </div>
        )}
      </Section>
      <Section title="Recent" count={recent.data?.length ?? ''}>
        {recent.data === null ? <Skeleton rows={2} /> : recent.data.length === 0 ? (
          <Empty icon="bell" title="Nothing to report yet">Alerts from broadcasts and posts show here, with whether each one reached Telegram and email.</Empty>
        ) : (
          <div className="list">
            {recent.data.map((a) => <AlertItem key={a.id} a={a} tz={tz} onOpen={a.entry_id ? () => go('calendar', { entry: a.entry_id! }) : undefined}
              onDismiss={edit ? () => void run(async () => { await api.dismissAlert(a.id); await recent.reload() }) : undefined} />)}
          </div>
        )}
        {edit && !!recent.data?.length && <ClearBar busy={busy} onClear={async (b, said) => { const r = await run(() => api.clearAlerts(b)); if (r) { await recent.reload(); toast(r.removed ? `${r.removed} alert${r.removed > 1 ? 's' : ''} cleared` : said) } }} />}
      </Section>
      {sheet === 'telegram' && s && <TelegramSheet s={s} onClose={() => setSheet(null)} onSave={async (b, andTest, done) => {
        if (await save(b, done ?? 'Telegram saved')) { setSheet(null); if (andTest) await test(false) }
      }} />}
      {sheet === 'email' && s && <EmailSheet s={s} onClose={() => setSheet(null)} onSave={async (b, andTest, done) => {
        if (await save(b, done ?? 'Email saved')) { setSheet(null); if (andTest) await test(false) }
      }} />}
    </>
  )
}

function OutletRow({ icon, name, on, ready, detail, edit, onOpen }: {
  icon: 'send' | 'mail'; name: string; on: boolean; ready: boolean; detail: string; edit: boolean; onOpen: () => void
}) {
  const tone: Tone = ready ? 'ok' : on ? 'warn' : ''
  const body = (
    <>
      <Glyph name={icon} tone={tone} />
      <span className="row-main">
        <span className="spread"><span className="row-title">{name}</span><Pill tone={tone}>{ready ? 'On' : on ? 'Not finished' : 'Off'}</Pill></span>
        <span className="muted clip">{detail}</span>
      </span>
      {edit && <span className="chev"><Icon name="chevron" size={20} /></span>}
    </>
  )
  return edit ? <button className="row" onClick={onOpen}>{body}</button> : <div className="row">{body}</div>
}

/** Clear old alerts from this list. The activity record they came from is never touched. */
function ClearBar({ busy, onClear }: { busy: boolean; onClear: (b: { kind?: AlertKind; older_than_days?: number }, nothing: string) => Promise<void> }) {
  const [days, setDays] = useState(7)
  const [all, setAll] = useState(false)
  return (
    <div className="stack-s" style={{ marginTop: 14 }}>
      <div className="cluster" style={{ flexWrap: 'wrap' }}>
        <button className="btn sm" disabled={busy} onClick={() => void onClear({ kind: 'update' }, 'No updates to clear')}>Clear updates</button>
        <span className="cluster" style={{ gap: 6 }}>
          <button className="btn sm" disabled={busy} onClick={() => void onClear({ older_than_days: days }, `Nothing is older than ${days} days`)}>Clear older than</button>
          <select className="select" style={{ width: 'auto' }} aria-label="Days" value={days} onChange={(e) => setDays(Number(e.target.value))}>
            {[1, 7, 14, 30, 90].map((d) => <option key={d} value={d}>{d} day{d > 1 ? 's' : ''}</option>)}
          </select>
        </span>
        <button className="btn sm quiet danger" disabled={busy} onClick={() => setAll(true)}>Clear all</button>
      </div>
      {all && (
        <Notice tone="warn">
          <p className="body-text">Clear every alert from this list? Alerts already sent to Telegram or email stay there. The activity record is not touched.</p>
          <div className="cluster" style={{ marginTop: 8 }}>
            <button className="btn danger" disabled={busy} onClick={() => { setAll(false); void onClear({}, 'Nothing to clear') }}>Yes, clear all</button>
            <button className="btn" onClick={() => setAll(false)}>Keep them</button>
          </div>
        </Notice>
      )}
    </div>
  )
}

function AlertItem({ a, tz, onOpen, onDismiss }: { a: AlertRow; tz: string; onOpen?: () => void; onDismiss?: () => void }) {
  const outlets = Object.entries(a.delivery).filter(([k]) => k in OUTLET_LABEL)
  return (
    <div className="row" style={{ alignItems: 'flex-start' }}>
      <Glyph name={a.kind === 'problem' ? 'alert' : 'check'} tone={a.kind === 'problem' ? 'bad' : 'ok'} />
      <span className="row-main">
        <span className="row-title">{a.title}</span>
        {a.body && <span className="muted">{a.body}</span>}
        <span className="cluster" style={{ flexWrap: 'wrap', marginTop: 4, gap: 6 }}>
          <span className="faint">{dateShort(a.created_at, tz)}, {timeOf(a.created_at, tz)}</span>
          {a.pending && <Pill tone="warn">Sending</Pill>}
          {outlets.map(([k, v]) => (
            <span key={k} title={v === 'sent' ? undefined : v}><Pill tone={v === 'sent' ? 'ok' : 'bad'}>{OUTLET_LABEL[k]} {v === 'sent' ? '✓' : 'failed'}</Pill></span>
          ))}
          {!a.pending && outlets.length === 0 && <span className="faint">· shown here only</span>}
        </span>
        {(onOpen || (onDismiss && !a.pending)) && (
          <span className="cluster" style={{ marginTop: 6, gap: 8 }}>
            {onOpen && <button className="btn sm" onClick={onOpen}>Open<Icon name="chevron" size={16} /></button>}
            {onDismiss && !a.pending && <button className="btn sm quiet" onClick={onDismiss}>Dismiss</button>}
          </span>
        )}
      </span>
    </div>
  )
}

function TelegramSheet({ s, onClose, onSave }: { s: AlertSettings; onClose: () => void; onSave: (b: AlertSettingsIn, andTest: boolean, done?: string) => Promise<void> }) {
  const [token, setToken] = useState('')
  const [chat, setChat] = useState({ id: s.telegram.chat_id, name: s.telegram.chat_name })
  const [chats, setChats] = useState<TelegramChat[] | null>(null)
  const [enabled, setEnabled] = useState(s.telegram.enabled || !s.telegram.has_token)
  const { busy, run } = useDo()
  const hasToken = s.telegram.has_token || !!token.trim()
  const find = async () => {
    const r = await run(() => api.telegramChats(token.trim() || null))
    if (r) { setChats(r.chats); if (r.chats.length === 1) setChat({ id: r.chats[0].id, name: r.chats[0].name }) }
  }
  const body = (): AlertSettingsIn => {
    const b = asInput(s)
    b.telegram = { enabled, chat_id: chat.id.trim(), chat_name: chat.name, token: token.trim() || null }
    return b
  }
  return (
    <Sheet title="Telegram alerts" eyebrow="Alerts" onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void onSave(body(), enabled) }}>
        <ol className="steps">
          <li>In Telegram, open <strong>@BotFather</strong>, send <code>/newbot</code> and follow its questions. It gives you a token.</li>
          <li>Paste the token below.</li>
          <li>Add the bot to the team's group (or open a chat with it) and send it any message, then tap <strong>Find my chat</strong>.</li>
        </ol>
        <Field label={s.telegram.has_token ? 'Bot token (saved; paste a new one to replace it)' : 'Bot token'}>
          <input className="input" type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)}
            placeholder={s.telegram.has_token ? '•••••••• saved' : '123456789:AA…'} />
        </Field>
        <div className="stack-s">
          <span className="eyebrow">Chat</span>
          <div className="cluster" style={{ flexWrap: 'wrap' }}>
            <button type="button" className="btn sm" disabled={busy || !hasToken} onClick={() => void find()}>Find my chat</button>
            {chat.id && <Pill tone="ok">{chat.name || chat.id}</Pill>}
          </div>
          {chats !== null && (chats.length === 0
            ? <Notice tone="warn">No messages yet. Send the bot a message (in the group, or directly), then try again.</Notice>
            : <div className="list">
                {chats.map((c) => (
                  <label key={c.id} className="row" style={{ cursor: 'pointer' }}>
                    <input type="radio" name="tg-chat" checked={chat.id === c.id} onChange={() => setChat({ id: c.id, name: c.name })} />
                    <span className="row-main"><span className="row-title">{c.name}</span><span className="faint">{c.type === 'private' ? 'Direct chat' : c.type === 'channel' ? 'Channel' : 'Group'}</span></span>
                  </label>
                ))}
              </div>)}
          <details>
            <summary className="faint" style={{ cursor: 'pointer' }}>Type the chat id instead</summary>
            <input className="input" style={{ marginTop: 8 }} value={chat.id} onChange={(e) => setChat({ id: e.target.value, name: '' })} placeholder="-1001234567890" aria-label="Chat id" />
          </details>
        </div>
        <label className="check"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} />Send alerts to Telegram</label>
        <Notice>The token is sealed on this server and never shown again, here or anywhere else.</Notice>
        <button className="btn primary block" disabled={busy || (enabled && (!hasToken || !chat.id.trim()))}>{enabled ? 'Save and send a test' : 'Save'}</button>
      </form>
      {(s.telegram.has_token || s.telegram.chat_id) && <RemoveOutlet name="Telegram" what="the bot token and chat" onRemove={() => {
        const b = asInput(s)
        b.telegram = { enabled: false, chat_id: '', chat_name: '', token: '' }
        return onSave(b, false, 'Telegram removed')
      }} />}
    </Sheet>
  )
}

function EmailSheet({ s, onClose, onSave }: { s: AlertSettings; onClose: () => void; onSave: (b: AlertSettingsIn, andTest: boolean, done?: string) => Promise<void> }) {
  const [f, setF] = useState({ ...s.email, to: s.email.to.join(', '), enabled: s.email.enabled || !s.email.host })
  const [password, setPassword] = useState('')
  const set = (k: keyof typeof f, v: string | number | boolean) => setF({ ...f, [k]: v })
  const to = f.to.split(/[\s,;]+/).filter(Boolean)
  const body = (): AlertSettingsIn => {
    const b = asInput(s)
    b.email = { enabled: f.enabled, host: f.host.trim(), port: Number(f.port) || 587, security: f.security, user: f.user.trim(), sender: f.sender.trim(), to, password: password || null }
    return b
  }
  return (
    <Sheet title="Email alerts" eyebrow="Alerts" onClose={onClose}>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void onSave(body(), f.enabled) }}>
        <Field label="Send to (separate addresses with commas)"><input className="input" value={f.to} onChange={(e) => set('to', e.target.value)} placeholder="pastor@example.org, media@example.org" required={f.enabled} /></Field>
        <div className="grid-2" style={{ display: 'grid', gridTemplateColumns: 'minmax(0, 2fr) minmax(0, 1fr)', gap: 12 }}>
          <Field label="Mail server"><input className="input" value={f.host} onChange={(e) => set('host', e.target.value)} placeholder="smtp.gmail.com" required={f.enabled} /></Field>
          <Field label="Port"><input className="input num" inputMode="numeric" value={f.port} onChange={(e) => set('port', e.target.value.replace(/\D/g, ''))} /></Field>
        </div>
        <div><div className="seg" role="group" aria-label="Connection security">
          {([['starttls', 'STARTTLS'], ['ssl', 'SSL'], ['none', 'None']] as const).map(([k, l]) => (
            <button type="button" key={k} aria-pressed={f.security === k} onClick={() => setF({ ...f, security: k, port: k === 'ssl' ? 465 : f.port === 465 ? 587 : f.port })}>{l}</button>
          ))}
        </div></div>
        <Field label="Sign in as"><input className="input" value={f.user} onChange={(e) => set('user', e.target.value)} placeholder="alerts@example.org" autoComplete="off" /></Field>
        <Field label={s.email.has_password ? 'Password (saved; type a new one to replace it)' : 'Password or app password'}>
          <input className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder={s.email.has_password ? '•••••••• saved' : ''} />
        </Field>
        <Field label="From (optional)"><input className="input" value={f.sender} onChange={(e) => set('sender', e.target.value)} placeholder="urPost <alerts@example.org>" /></Field>
        <label className="check"><input type="checkbox" checked={f.enabled} onChange={(e) => set('enabled', e.target.checked)} />Send alerts by email</label>
        <Notice>For Gmail use smtp.gmail.com, port 587, STARTTLS and an app password. The password is sealed on this server and never shown again.</Notice>
        <button className="btn primary block" disabled={f.enabled && (!f.host.trim() || to.length === 0)}>{f.enabled ? 'Save and send a test' : 'Save'}</button>
      </form>
      {(s.email.host || s.email.has_password) && <RemoveOutlet name="Email" what="the mail server, password and addresses" onRemove={() => {
        const b = asInput(s)
        b.email = { enabled: false, host: '', port: 587, security: 'starttls', user: '', sender: '', to: [], password: '' }
        return onSave(b, false, 'Email removed')
      }} />}
    </Sheet>
  )
}

/** Stops alerts going to an outlet and forgets its settings, the sealed token or password included. */
function RemoveOutlet({ name, what, onRemove }: { name: string; what: string; onRemove: () => Promise<void> }) {
  const [confirm, setConfirm] = useState(false)
  const [busy, setBusy] = useState(false)
  return (
    <div className="danger-zone stack-s">
      <p className="eyebrow">Remove</p>
      {confirm ? (
        <>
          <p className="muted">Alerts stop going to {name}, and {what} are erased from this server. Past alerts stay in the list.</p>
          <div className="cluster">
            <button className="btn danger" disabled={busy} onClick={async () => { setBusy(true); try { await onRemove() } finally { setBusy(false) } }}>Yes, remove {name}</button>
            <button className="btn" onClick={() => setConfirm(false)}>Keep</button>
          </div>
        </>
      ) : <div><button className="btn quiet danger" onClick={() => setConfirm(true)}>Remove {name}</button></div>}
    </div>
  )
}

/** The key for the free outside check (a Cloudflare Worker): it asks core every minute and tells the team if core goes quiet. */
function OutsideCheck() {
  const st = useLoad(() => api.heartbeatSettings())
  const { busy, run } = useDo()
  const toast = useToast()
  const [key, setKey] = useState<string | null>(null)
  const s = st.data
  return (
    <Section title="Outside check">
      <div className="card" style={{ padding: 14, display: 'flex', flexDirection: 'column', gap: 10 }}>
        <p className="muted">If the server goes quiet, nothing on it can say so. A free check that runs on Cloudflare asks urPost every minute and messages the team after 3 misses. It needs a key to ask with. Setup steps are in <code>deploy/cloudflare/heartbeat/README.md</code>.</p>
        <p className="faint">{!s ? '' : s.token_set ? 'A key is set.' : s.env_token ? 'A key is set in the server\'s settings file.' : 'No key yet.'}</p>
        {key && <><code className="outside-key">{key}</code><p className="faint">Shown once. Put it in the Worker as HEARTBEAT_TOKEN.</p>
          <div><button className="btn sm" onClick={() => { void navigator.clipboard?.writeText(key).then(() => toast('Copied'), () => toast('Select it and copy', 'bad')) }}>Copy</button></div></>}
        <div className="cluster">
          <button className="btn" disabled={busy} onClick={() => void run(async () => { setKey((await api.heartbeatMake()).token); await st.reload() })}>{s?.token_set ? 'Make a new key' : 'Make a key'}</button>
          {s?.token_set && <button className="btn danger" disabled={busy} onClick={() => void run(async () => { await api.heartbeatForget(); setKey(null); await st.reload() }, 'Key removed')}>Remove</button>}
        </div>
        {s?.token_set && <p className="faint">A new key replaces the old one; update the Worker too.</p>}
      </div>
    </Section>
  )
}
