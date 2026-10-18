import { useState } from 'react'
import { api } from '../api'
import { Card, Err, Field, useAction } from '../ui'

export function Auth({ onDone, needsSetup, setNeedsSetup }: { onDone: () => void; needsSetup: boolean; setNeedsSetup: (b: boolean) => void }) {
  const [f, setF] = useState({ org_name: '', slug: '', email: '', name: '', password: '' })
  const { busy, error, run } = useAction()
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value })

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    const ok = await run(async () => {
      if (needsSetup) {
        await api.setup({ ...f, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone })
      } else {
        await api.login(f.email, f.password)
      }
      return true
    })
    if (ok) onDone()
  }

  return (
    <div className="center">
      <h1>urPost</h1>
      <Card title={needsSetup ? 'Set up your organization' : 'Sign in'}>
        <form onSubmit={submit}>
          {needsSetup && (
            <>
              <Field label="Organization name"><input value={f.org_name} onChange={set('org_name')} required /></Field>
              <Field label="Short name for the address (letters, numbers, dashes)">
                <input value={f.slug} onChange={set('slug')} pattern="[a-z0-9][a-z0-9\-]{1,62}" required />
              </Field>
              <Field label="Your name"><input value={f.name} onChange={set('name')} /></Field>
            </>
          )}
          <Field label="Email"><input type="email" value={f.email} onChange={set('email')} autoComplete="username" required /></Field>
          <Field label={needsSetup ? 'Password (10 or more characters)' : 'Password'}>
            <input type="password" value={f.password} onChange={set('password')} minLength={needsSetup ? 10 : 1}
              autoComplete={needsSetup ? 'new-password' : 'current-password'} required />
          </Field>
          <Err text={error} />
          <div className="row">
            <button className="primary" disabled={busy}>{needsSetup ? 'Create' : 'Sign in'}</button>
            <button type="button" onClick={() => setNeedsSetup(!needsSetup)}>
              {needsSetup ? 'I already have an account' : 'First time here?'}
            </button>
          </div>
        </form>
      </Card>
    </div>
  )
}
