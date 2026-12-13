import { useState } from 'react'
import { api, can, type AddonToken, type Bundled, type Job } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, timeOf, useDo, useLoad, useToast, type IconName, type Tone } from '../ui'

/** What each permission lets an add-on do, in plain words. There is deliberately no "approve". */
const SCOPES: { key: string; label: string; hint: string }[] = [
  { key: 'jobs.work', label: 'Take jobs', hint: 'Pick up work queued for it and report back.' },
  { key: 'media.read', label: 'Read library files', hint: 'Download recordings and images to work on.' },
  { key: 'media.attach', label: 'Add files it makes', hint: 'Save transcripts, clips and thumbnails to the library.' },
  { key: 'drafts.create', label: 'Write drafts', hint: 'Drafts only. A person always approves.' },
  { key: 'events.read', label: 'Follow what happens', hint: 'See new recordings, approvals and finished broadcasts.' },
]
const JOB_TONE: Record<Job['status'], Tone> = { queued: 'warn', leased: 'gold', succeeded: 'ok', failed: 'bad', canceled: '' }
const JOB_LABEL: Record<string, string> = { transcribe: 'Transcript', draft: 'AI drafts' }
const BUNDLED_ICON: Record<string, IconName> = { transcripts: 'mic', 'ai-drafts': 'spark' }
const PROVIDERS: { key: 'anthropic' | 'openai' | 'compatible'; label: string; model: string; models: string[] }[] = [
  { key: 'anthropic', label: 'Claude', model: 'claude-opus-5-5', models: ['claude-opus-5-5', 'claude-sonnet-5-5', 'claude-haiku-5-5'] },
  { key: 'openai', label: 'OpenAI', model: 'gpt-5-mini', models: ['gpt-5-mini', 'gpt-5'] },
  { key: 'compatible', label: 'Other server', model: '', models: [] },
]
const providerLabel = (k: string | null) => PROVIDERS.find((p) => p.key === k)?.label ?? 'AI'

export function AddOnsScreen() {
  const { me, go } = useStore()
  const tokens = useLoad(() => api.addons())
  const jobs = useLoad(() => api.jobs())
  const bundled = useLoad(() => api.bundled())
  const [aiFor, setAiFor] = useState<Bundled | null>(null)
  const [adding, setAdding] = useState(false)
  const [made, setMade] = useState<AddonToken | null>(null)
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const live = (tokens.data ?? []).filter((t) => !t.revoked && !t.bundle)
  const old = (tokens.data ?? []).filter((t) => t.revoked && !t.bundle)
  const reload = async () => { await Promise.all([tokens.reload(), bundled.reload(), jobs.reload()]) }
  return (
    <>
      <PageHead title="Add-ons" lede="Separate programs, like transcripts, that do work for us. They can read files and write drafts, but never approve anything or touch a broadcast.">
        <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add</button>
      </PageHead>
      <Section title="Included with this server">
        {bundled.data === null ? <Skeleton rows={2} /> : (
          <div className="list">
            {bundled.data.map((b) => <BundledRow key={b.slug} b={b} tz={tz} onChanged={reload} onSetUp={() => setAiFor(b)} />)}
          </div>
        )}
        <div className="list" style={{ marginTop: 12 }}>
          <button className="row" onClick={() => go('brand')}>
            <Glyph name="spark" tone="gold" />
            <span className="row-main"><span className="row-title">Brand voice</span><span className="muted">How AI drafts should sound: names, voice, words to avoid</span></span>
            <span className="chev"><Icon name="chevron" size={20} /></span>
          </button>
        </div>
      </Section>
      <Section title="Connected by hand">
      {tokens.data === null ? <Skeleton rows={2} /> : live.length === 0 ? (
        <Empty icon="plug" title="Nothing connected by hand" action={<button className="btn" onClick={() => setAdding(true)}>Connect an add-on</button>}>
          An add-on running somewhere else, like a GPU computer at church, gets its own key. You see the key once, then paste it into the add-on's settings.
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
      </Section>
      <Section title="Recent jobs" count={jobs.data?.length ?? ''}>
        {jobs.data === null ? <Skeleton rows={1} /> : jobs.data.length === 0 ? <p className="muted">Nothing queued yet.</p> : (
          <div className="list">
            {jobs.data.slice(0, 12).map((j) => (
              <div className="row" key={j.id}>
                <span className="row-main">
                  <span className="row-title">{JOB_LABEL[j.kind] ?? j.kind}</span>
                  <span className="faint">{dateShort(j.created_at, tz)}, {timeOf(j.created_at, tz)}{j.status === 'queued' && j.waiting ? ` · ${j.waiting}` : j.error ? ` · ${j.error}` : ''}</span>
                </span>
                {j.held && can(me, 'jobs.force') && <button className="btn sm" disabled={busy} onClick={() => { if (window.confirm(`Start this now? It is waiting because: ${(j.waiting ?? '').charAt(0).toLowerCase()}${(j.waiting ?? '').slice(1)}. Heavy work during a service shares the server with the live broadcast.`)) void run(async () => { await api.forceJob(j.id); await jobs.reload() }, 'Starting now') }}>Start now</button>}
                <Pill tone={JOB_TONE[j.status]}>{j.status === 'leased' ? `Working ${Math.round(j.progress * 100)}%` : j.status}</Pill>
              </div>
            ))}
          </div>
        )}
      </Section>
      {adding && <AddSheet onClose={() => setAdding(false)} onMade={async (t) => { setAdding(false); setMade(t); await tokens.reload() }} />}
      {made && <KeySheet token={made} onClose={() => setMade(null)} />}
      {aiFor?.settings && <AISheet b={aiFor} onClose={() => setAiFor(null)} onSaved={async () => { setAiFor(null); await reload() }} />}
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
        <code className="key-out">{token.token}</code>
        <button className="btn primary block" onClick={() => void copy()}>Copy key</button>
        <button className="btn block quiet" onClick={onClose}>I've saved it</button>
      </div>
    </Sheet>
  )
}

/** One included add-on: it runs beside this server and gets its key straight from it, so nobody copies one. */
function BundledRow({ b, tz, onChanged, onSetUp }: { b: Bundled; tz: string; onChanged: () => Promise<void>; onSetUp: () => void }) {
  const { busy, run } = useDo()
  const needsAI = b.settings !== null && !b.settings.ready
  const tone: Tone = !b.on ? '' : needsAI || !b.last_used_at ? 'warn' : 'ok'
  const status = !b.installed ? 'Not installed on this server'
    : !b.on ? 'Off'
    : b.last_used_at ? `On · last heard from ${dateShort(b.last_used_at, tz)}, ${timeOf(b.last_used_at, tz)}`
    : 'On · starting up'
  return (
    <div className="row" style={{ alignItems: 'flex-start' }}>
      <Glyph name={BUNDLED_ICON[b.slug] ?? 'plug'} tone={tone} />
      <span className="row-main">
        <span className="spread"><span className="row-title">{b.name}</span>{b.on && <Pill tone={tone}>{needsAI ? 'Needs an AI key' : 'On'}</Pill>}</span>
        <span className="muted">{b.blurb}</span>
        <span className="faint">{status}</span>
        {b.settings && (
          <span className="faint">
            <Icon name="key" size={13} /> {b.settings.uses_ask_key ? 'Uses the AI key from Settings › AI providers › Writing' : b.settings.provider ? `${providerLabel(b.settings.provider)} · ${b.settings.model} · key ${b.settings.has_key ? 'set' : 'not set'}` : 'No AI chosen yet'}
          </span>
        )}
        <span className="cluster" style={{ flexWrap: 'wrap', marginTop: 8 }}>
          {b.installed && !b.on && (
            <button className="btn sm primary" disabled={busy} onClick={() => void run(async () => { await api.turnOn(b.slug); await onChanged() }, `${b.name} turned on`)}>Turn on</button>
          )}
          {b.settings && <button className={`btn sm ${b.on && needsAI ? 'primary' : ''}`} onClick={onSetUp}>{b.settings.ready ? 'Change the AI' : 'Set up the AI'}</button>}
          {b.on && (
            <button className="btn sm quiet" disabled={busy} onClick={() => {
              if (window.confirm(`Turn off ${b.name}? It stops taking new work; nothing already made is removed.`)) void run(async () => { await api.turnOff(b.slug); await onChanged() }, `${b.name} turned off`)
            }}>Turn off</button>
          )}
        </span>
      </span>
    </div>
  )
}

/** Which AI writes the drafts. The key goes in once and is never shown again, to anyone. */
function AISheet({ b, onClose, onSaved }: { b: Bundled; onClose: () => void; onSaved: () => void }) {
  const cur = b.settings!
  const [provider, setProvider] = useState(cur.provider ?? 'anthropic')
  const [model, setModel] = useState(cur.model || PROVIDERS[0].model)
  const [base, setBase] = useState(cur.base_url)
  const [key, setKey] = useState('')
  const { busy, run } = useDo()
  const p = PROVIDERS.find((x) => x.key === provider)!
  const keepsKey = cur.has_key && cur.provider === provider
  const pick = (k: typeof provider) => { setProvider(k); setModel(k === cur.provider ? cur.model : PROVIDERS.find((x) => x.key === k)!.model) }
  return (
    <Sheet title="Set up the AI" eyebrow={b.name} onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        if (await run(() => api.saveAddonSettings(b.slug, { provider, model: model.trim(), base_url: base.trim(), api_key: key.trim() ? key.trim() : keepsKey ? null : '' }), 'AI saved')) onSaved()
      }}>
        <div><div className="seg" role="group" aria-label="AI provider">
          {PROVIDERS.map((x) => <button type="button" key={x.key} aria-pressed={provider === x.key} onClick={() => pick(x.key)}>{x.label}</button>)}
        </div></div>
        <Field label="Model">
          <input className="input" value={model} onChange={(e) => setModel(e.target.value)} list="ai-models" placeholder={p.model || 'the model name your server uses'} required={provider === 'compatible'} />
          <datalist id="ai-models">{p.models.map((m) => <option key={m} value={m} />)}</datalist>
        </Field>
        {provider === 'compatible' && (
          <Field label="Server address"><input className="input" value={base} onChange={(e) => setBase(e.target.value)} placeholder="https://ai.example.org/v1" required /></Field>
        )}
        <Field label={keepsKey ? 'API key (saved; type a new one to replace it)' : 'API key'}>
          <input className="input" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={keepsKey ? '•••••••• saved' : provider === 'anthropic' ? 'sk-ant-…' : 'sk-…'} required={!keepsKey} />
        </Field>
        <Notice>The key is sealed on this server. It is never shown again, here or anywhere else; only the AI drafts add-on uses it. What the AI writes is always a draft for a person to approve.</Notice>
        <button className="btn primary block" disabled={busy || (!key.trim() && !keepsKey)}>Save</button>
      </form>
    </Sheet>
  )
}
