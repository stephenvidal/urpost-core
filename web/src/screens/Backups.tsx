import { useState } from 'react'
import { api } from '../api'
import { useStore } from '../store'
import { dateShort, Notice, PageHead, Pill, Skeleton, timeOf, useDo, useLoad, useToast } from '../ui'

/** The nightly backup and its encrypted off-site copy in the church's own R2 bucket. */
export function BackupsScreen() {
  const { me, go } = useStore()
  const tz = me.org.timezone
  const { data: s, error, reload } = useLoad(() => api.offsite())
  const { busy, run } = useDo()
  const toast = useToast()
  const [key, setKey] = useState('')
  const when = (iso: string | null) => (iso ? `${dateShort(iso, tz)} ${timeOf(iso, tz)}` : 'never')
  return (
    <>
      <PageHead title="Backups" lede="A copy of everything is made each night on this server, and an encrypted copy can go to R2 in case the server is lost." />
      {error && <Notice tone="bad">{error}</Notice>}
      {!s && !error && <Skeleton />}
      {s && (
        <>
          <section className="card stack-s" style={{ padding: 20, marginBottom: 16 }}>
            <h2>On this server</h2>
            <p className="faint">{s.local_count ? `${s.local_count} nightly backups kept. The newest is ${s.local_age_h} hours old.` : 'No backup has been made yet.'} They hold the database and the key to every stored login, so they must not be the only copy.</p>
          </section>
          <section className="card stack-s" style={{ padding: 20, marginBottom: 16 }}>
            <h2>Off-site copy in R2 <Pill tone={s.enabled ? 'ok' : ''}>{s.enabled ? 'On' : 'Off'}</Pill></h2>
            <p className="faint">Each nightly backup is encrypted here with a recovery key, then copied to your R2 bucket. The last seven days are kept. Cloudflare only ever sees scrambled data.</p>
            {!s.r2_ready && <Notice>Save your R2 login first: <button className="btn sm" onClick={() => go('streambox')}>Open Streambox</button></Notice>}
            {key && (
              <Notice tone="bad">
                <strong>Your recovery key. It is shown only now.</strong> Without it a copy cannot be opened if this server is lost. Keep it in your password manager.
                <code style={{ display: 'block', wordBreak: 'break-all', margin: '8px 0' }}>{key}</code>
                <button className="btn sm" onClick={() => { void navigator.clipboard?.writeText(key); toast('Copied') }}>Copy</button>{' '}
                <button className="btn sm" onClick={() => setKey('')}>I have saved it</button>
              </Notice>
            )}
            {s.enabled && (
              <p className="faint">
                Last copy: {when(s.last_ok_at)}. Last restore test: {when(s.last_verified_at)}.
                {s.last_error && <> <strong>Last problem:</strong> {s.last_error}</>}
              </p>
            )}
            <div className="cluster">
              {!s.enabled && <button className="btn primary" disabled={busy || !s.r2_ready} onClick={async () => { const r = await run(() => api.offsiteEnable()); if (r) { setKey(r.recovery_key); await reload() } }}>Turn on off-site copy</button>}
              {s.enabled && <button className="btn primary" disabled={busy} onClick={async () => { if (await run(() => api.offsiteRun(), 'Copied to R2')) await reload() }}>Back up now</button>}
              {s.enabled && <button className="btn" disabled={busy || !s.last_ok_at} onClick={async () => { const r = await run(() => api.offsiteVerify()); if (r) { toast(`Restore test passed: database ok${r.result.key ? ', key present' : ''}`); await reload() } }}>Test a restore</button>}
              {s.enabled && <button className="btn quiet" disabled={busy} onClick={async () => { if (window.confirm('Turn off the off-site copy? Copies already in R2 stay there.') && (await run(() => api.offsiteOff(), 'Turned off'))) await reload() }}>Turn off</button>}
            </div>
          </section>
        </>
      )}
    </>
  )
}
