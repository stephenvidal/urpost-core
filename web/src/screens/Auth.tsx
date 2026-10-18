import { useState } from 'react'
import { api } from '../api'
import { Field, Icon, Notice } from '../ui'

export function Auth({ onDone, needsSetup, setNeedsSetup }: { onDone: () => void; needsSetup: boolean; setNeedsSetup: (b: boolean) => void }) {
  const [f, setF] = useState({ org_name: '', slug: '', email: '', name: '', password: '' })
  const [error, setError] = useState('')
  const [busy] = useState(false)
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      await (needsSetup
        ? api.setup({ ...f, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone })
        : api.login(f.email, f.password))
      onDone()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    }
  }

  return (
    <div className="gate">
      <aside className="gate-side" aria-hidden="true">
        <div className="cluster"><span className="brand-tile" style={{ width: 44, height: 44 }}>uP</span><strong style={{ fontFamily: 'var(--display)', fontSize: 20 }}>urPost</strong></div>
        <div>
          <p className="eyebrow">Content operations</p>
          <h2>One recording, everywhere it belongs.</h2>
          <p>Approve once. It goes out on time, never twice, and every send leaves a receipt.</p>
        </div>
        <p className="faint" style={{ color: '#9aa7cf' }}>Self-hosted. Your data stays on your server.</p>
      </aside>
      <main className="gate-main">
        <form className="gate-card" onSubmit={submit}>
          <span className="brand-tile">uP</span>
          <div>
            <h1 className="h-page" style={{ fontSize: 30 }}>{needsSetup ? 'Set up your organization' : 'Welcome back'}</h1>
            <p className="lede" style={{ marginTop: 6 }}>{needsSetup ? 'This creates your organization and its owner account.' : 'Sign in to see what is coming up.'}</p>
          </div>
          {needsSetup && (
            <>
              <Field label="Organization name"><input className="input" value={f.org_name} onChange={set('org_name')} required /></Field>
              <Field label="Short name (letters, numbers, dashes)"><input className="input" value={f.slug} onChange={set('slug')} pattern="[a-z0-9][a-z0-9\-]{1,62}" required /></Field>
              <Field label="Your name"><input className="input" value={f.name} onChange={set('name')} autoComplete="name" /></Field>
            </>
          )}
          <Field label="Email"><input className="input" type="email" value={f.email} onChange={set('email')} autoComplete="username" required /></Field>
          <Field label={needsSetup ? 'Password, 10 or more characters' : 'Password'}>
            <input className="input" type="password" value={f.password} onChange={set('password')} minLength={needsSetup ? 10 : 1} autoComplete={needsSetup ? 'new-password' : 'current-password'} required />
          </Field>
          {error && <Notice tone="bad">{error}</Notice>}
          <button className="btn primary block" disabled={busy}>{needsSetup ? 'Create organization' : 'Sign in'}<Icon name="chevron" size={18} /></button>
          <button type="button" className="btn quiet block" onClick={() => setNeedsSetup(!needsSetup)}>{needsSetup ? 'I already have an account' : 'First time here? Set up'}</button>
        </form>
      </main>
    </div>
  )
}
