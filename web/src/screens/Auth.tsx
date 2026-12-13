import { useEffect, useState } from 'react'
import { api, roleLabel, ROLE_INFO, type InviteInfo } from '../api'
import { Field, Icon, LogoGlyph, Notice, Wordmark } from '../ui'

const inviteToken = () => new URLSearchParams(window.location.search).get('invite') ?? ''

/** A password box with a show/hide button, so a long new password can be checked before it is saved. */
export function PasswordInput({ value, onChange, autoComplete, minLength, label = 'Password' }: { value: string; onChange: (v: string) => void; autoComplete: string; minLength?: number; label?: string }) {
  const [show, setShow] = useState(false)
  return (
    <span className="pw">
      <input className="input" type={show ? 'text' : 'password'} value={value} onChange={(e) => onChange(e.target.value)} minLength={minLength} autoComplete={autoComplete} required aria-label={label} />
      <button type="button" className="icon-btn" aria-label={show ? 'Hide password' : 'Show password'} aria-pressed={show} onClick={() => setShow(!show)}><Icon name={show ? 'eyeoff' : 'eye'} size={18} /></button>
    </span>
  )
}

export function Auth({ onDone, needsSetup, slug, codeRequired }: { onDone: () => void; needsSetup: boolean; slug?: string; codeRequired?: boolean }) {
  const [token] = useState(inviteToken)
  const [invite, setInvite] = useState<InviteInfo | null>(null)
  const [inviteError, setInviteError] = useState('')
  const [f, setF] = useState({ org_name: '', slug: slug ?? '', setup_code: '', email: '', name: '', password: '' })
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })
  const slugOf = (name: string) => name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40)

  useEffect(() => {
    if (!token) return
    api.inviteInfo(token).then((i) => { setInvite(i); setF((x) => ({ ...x, name: i.name, email: i.email })) })
      .catch((e) => setInviteError(e instanceof Error ? e.message : String(e)))
  }, [token])

  const mode: 'invite' | 'setup' | 'login' = token && !inviteError ? 'invite' : needsSetup ? 'setup' : 'login'

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      if (mode === 'invite') {
        await api.acceptInvite(token, { name: f.name, password: f.password })
        window.history.replaceState(null, '', window.location.pathname)
      } else if (mode === 'setup') {
        await api.setup({ ...f, slug: f.slug || slugOf(f.org_name), timezone: Intl.DateTimeFormat().resolvedOptions().timeZone })
      } else {
        await api.login(f.email, f.password)
      }
      onDone()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  const head = mode === 'invite'
    ? { title: invite ? `Join ${invite.org}` : 'Opening your invite…', lede: invite ? `You're invited as ${roleLabel(invite.role)}. ${ROLE_INFO[invite.role]?.does ?? ''}` : '' }
    : mode === 'setup' ? { title: 'Set up your church', lede: 'This creates your organization and its owner account. Everyone else joins by invite.' }
      : { title: 'Welcome back', lede: 'Sign in to see what is coming up.' }

  return (
    <div className="gate">
      <aside className="gate-side" aria-hidden="true">
        <Wordmark size={44} />
        <LogoGlyph size={300} className="wm" />
        <div>
          <p className="eyebrow">Content operations</p>
          <h2>One recording, everywhere it belongs.</h2>
          <p>Approve once. It goes out on time, never twice, and every send leaves a receipt.</p>
        </div>
        <p className="faint" style={{ color: '#9aa7cf' }}>Self-hosted. Your data stays on your server.</p>
      </aside>
      <main className="gate-main">
        <form className="gate-card" onSubmit={submit}>
          <Wordmark size={48} />
          <div className="stack-s">
            <h1 className="h-page gate-title">{head.title}</h1>
            {head.lede && <p className="lede">{head.lede}</p>}
          </div>
          {inviteError && <Notice tone="warn">{inviteError} You can still sign in below if you already joined.</Notice>}
          {mode === 'setup' && (
            <>
              <Field label="Church or organization name"><input className="input" value={f.org_name} onChange={(e) => setF({ ...f, org_name: e.target.value, slug: slug ?? slugOf(e.target.value) })} autoComplete="organization" required /></Field>
              {codeRequired && <Field label="Installation setup code"><input className="input" type="password" required autoComplete="off" value={f.setup_code} onChange={set('setup_code')} /></Field>}
              <Field label="Short name for addresses"><input className="input" readOnly={!!slug} value={f.slug} onChange={set('slug')} pattern="[a-z0-9][a-z0-9\-]{1,62}" required /></Field>
            </>
          )}
          {mode !== 'login' && <Field label="Your name"><input className="input" value={f.name} onChange={set('name')} autoComplete="name" /></Field>}
          {mode === 'invite'
            ? <Field label="Email"><input className="input" type="email" value={f.email} readOnly autoComplete="username" /></Field>
            : <Field label="Email"><input className="input" type="email" value={f.email} onChange={set('email')} autoComplete="username" autoFocus={mode === 'login'} required /></Field>}
          <Field label={mode === 'login' ? 'Password' : invite?.has_account ? 'Your existing password' : 'Choose a password, 10 or more characters'}>
            <PasswordInput value={f.password} onChange={(v) => setF({ ...f, password: v })} minLength={mode === 'login' || invite?.has_account ? 1 : 10} autoComplete={mode === 'login' || invite?.has_account ? 'current-password' : 'new-password'} />
          </Field>
          {error && <Notice tone="bad">{error}</Notice>}
          <button className="btn primary block" disabled={busy || (mode === 'invite' && !invite)}>
            {mode === 'invite' ? 'Join the team' : mode === 'setup' ? 'Create organization' : 'Sign in'}<Icon name="chevron" size={18} />
          </button>
          {mode === 'login' && <p className="faint gate-foot">Forgot your password, or new here? Ask an owner or admin of your church for an invite link.</p>}
          {mode === 'invite' && invite && <p className="faint gate-foot">Already on this team? <a href="/">Sign in instead</a>.</p>}
        </form>
      </main>
    </div>
  )
}
