import { useState } from 'react'
import { api, type AddonToken, type Job } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, timeOf, useDo, useLoad, useToast, type Tone } from '../ui'

/** What each permission lets an add-on do, in plain words. There is deliberately no "approve". */
const SCOPES: { key: string; label: string; hint: string }[] = [
  { key: 'jobs.work', label: 'Take jobs', hint: 'Pick up work queued for it and report back.' },
  { key: 'media.read', label: 'Read library files', hint: 'Download recordings and images to work on.' },
  { key: 'media.attach', label: 'Add files it makes', hint: 'Save transcripts, clips and thumbnails to the library.' },
  { key: 'drafts.create', label: 'Write drafts', hint: 'Drafts only. A person always approves.' },
  { key: 'events.read', label: 'Follow what happens', hint: 'See new recordings, approvals and finished broadcasts.' },
]
const JOB_TONE: Record<Job['status'], Tone> = { queued: 'warn', leased: 'gold', succeeded: 'ok', failed: 'bad', canceled: '' }

export function AddOnsScreen() {
  const { me } = useStore()
  const tokens = useLoad(() => api.addons())
  const jobs = useLoad(() => api.jobs())
  const [adding, setAdding] = useState(false)
  const [made, setMade] = useState<AddonToken | null>(null)
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const live = (tokens.data ?? []).filter((t) => !t.revoked)
  const old = (tokens.data ?? []).filter((t) => t.revoked)
  return (
    <>
      <PageHead eyebrow="Add-ons" title="Helpers that plug in">
        <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add</button>
      </PageHead>
      <p className="muted" style={{ marginBottom: 16, maxWidth: '60ch' }}>
        An add-on is a separate program, like transcripts, that does work for us. It can read files and write drafts, but it can never approve anything or touch a broadcast.
      </p>
      {tokens.data === null ? <Skeleton rows={2} /> : live.length === 0 ? (
        <Empty icon="plug" title="No add-ons connected" action={<button className="btn primary" onClick={() => setAdding(true)}>Connect an add-on</button>}>
          Each add-on gets its own key. You see the key once, then paste it into the add-on's settings.
        </Empty>
      ) : (
        <div className="list">
          {live.map((t) => (
            <div className="row" key={t.id} style={{ alignItems: 'flex-start' }}>
              <Glyph name="plug" tone={t.last_used_at ? 'ok' : 'warn'} />
              <span className="row-main">
                <span className="row-title">{t.name}</span>
                <span className="muted">{t.kinds.length ? `Does: ${t.kinds.join(', ')}` : 'Reads and drafts only'}</span>
                <span className="faint">{t.last_used_at ? `Last heard from ${dateShort(t.last_used_at, tz)}, ${timeOf(t.last_used_at, tz)}` : 'Hasn\'t connected yet'}</span>
                <span className="cluster" style={{ flexWrap: 'wrap', marginTop: 4 }}>
                  {t.scopes.map((s) => <Pill key={s}>{SCOPES.find((x) => x.key === s)?.label ?? s}</Pill>)}
                </span>
              </span>
              <button className="btn sm quiet" disabled={busy} onClick={() => { if (window.confirm(`Turn off ${t.name}? Its key stops working now.`)) void run(async () => { await api.revokeAddon(t.id); await tokens.reload() }, 'Add-on turned off') }}>Turn off</button>
            </div>
          ))}
        </div>
      )}
      {old.length > 0 && <p className="faint" style={{ marginTop: 12 }}>Turned off: {old.map((t) => t.name).join(', ')}</p>}
      <Section title="Recent jobs" count={jobs.data?.length ?? ''}>
        {jobs.data === null ? <Skeleton rows={1} /> : jobs.data.length === 0 ? <p className="muted">Nothing queued yet.</p> : (
          <div className="list">
            {jobs.data.slice(0, 12).map((j) => (
              <div className="row" key={j.id}>
                <span className="row-main">
                  <span className="row-title">{j.kind}</span>
                  <span className="faint">{dateShort(j.created_at, tz)}, {timeOf(j.created_at, tz)}{j.error ? ` · ${j.error}` : ''}</span>
                </span>
                <Pill tone={JOB_TONE[j.status]}>{j.status === 'leased' ? `Working ${Math.round(j.progress * 100)}%` : j.status}</Pill>
              </div>
            ))}
          </div>
        )}
      </Section>
      {adding && <AddSheet onClose={() => setAdding(false)} onMade={async (t) => { setAdding(false); setMade(t); await tokens.reload() }} />}
      {made && <KeySheet token={made} onClose={() => setMade(null)} />}
    </>
  )
}

function AddSheet({ onClose, onMade }: { onClose: () => void; onMade: (t: AddonToken) => void }) {
  const [name, setName] = useState('')
  const [kinds, setKinds] = useState('')
  const [scopes, setScopes] = useState<string[]>(['jobs.work', 'media.read', 'media.attach', 'drafts.create'])
  const { busy, run } = useDo()
  const toggle = (k: string) => setScopes((s) => (s.includes(k) ? s.filter((x) => x !== k) : [...s, k]))
  return (
    <Sheet title="Connect an add-on" eyebrow="Add-ons" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        const t = await run(() => api.createAddon({ name: name.trim(), scopes, kinds: kinds.split(/[\s,]+/).filter(Boolean) }))
        if (t) onMade(t)
      }}>
        <Field label="Name"><input className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="Transcripts" required /></Field>
        <Field label="Kinds of work it does (separate with commas)"><input className="input" value={kinds} onChange={(e) => setKinds(e.target.value)} placeholder="transcribe" /></Field>
        <fieldset className="stack-s" style={{ border: 0, padding: 0, margin: 0 }}>
          <legend className="eyebrow" style={{ marginBottom: 6 }}>What it may do</legend>
          {SCOPES.map((s) => (
            <label key={s.key} className="row" style={{ cursor: 'pointer' }}>
              <input type="checkbox" checked={scopes.includes(s.key)} onChange={() => toggle(s.key)} />
              <span className="row-main"><span className="row-title">{s.label}</span><span className="faint">{s.hint}</span></span>
            </label>
          ))}
        </fieldset>
        <Notice>Approving content stays with people. No setting here can change that.</Notice>
        <button className="btn primary block" disabled={busy || !name.trim()}>Create key</button>
      </form>
    </Sheet>
  )
}

/** The key is shown once; after this sheet closes only a hash exists. */
function KeySheet({ token, onClose }: { token: AddonToken; onClose: () => void }) {
  const toast = useToast()
  const copy = async () => {
    try { await navigator.clipboard.writeText(token.token ?? ''); toast('Key copied') } catch { toast('Select the key and copy it by hand', 'bad') }
  }
  return (
    <Sheet title={`Key for ${token.name}`} eyebrow="Add-ons" onClose={onClose}>
      <div className="stack">
        <Notice tone="warn">Copy this now. For safety it is never shown again; if it's lost, turn the add-on off and make a new one.</Notice>
        <code className="input" style={{ wordBreak: 'break-all', userSelect: 'all', display: 'block', padding: 12 }}>{token.token}</code>
        <button className="btn primary block" onClick={() => void copy()}>Copy key</button>
        <button className="btn block quiet" onClick={onClose}>I've saved it</button>
      </div>
    </Sheet>
  )
}
