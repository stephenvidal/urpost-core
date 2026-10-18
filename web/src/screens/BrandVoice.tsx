import { useEffect, useState, type ReactNode } from 'react'
import { api, type BrandData, type BrandPlatform, type BrandSpeaker, type BrandState } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Glyph, Icon, Notice, PageHead, Pill, Skeleton, timeOf, useDo, useLoad } from '../ui'

const PLATFORM_LABEL: Record<BrandPlatform, string> = { facebook: 'Facebook', instagram: 'Instagram', youtube: 'YouTube' }
const PLATFORM_HINT: Record<BrandPlatform, string> = {
  facebook: '2 to 4 sentences, end with a question or a reading',
  instagram: 'Short lines, the first one stands alone',
  youtube: 'No hashtags in descriptions',
}

/** Which fields each section holds, for the "Changed" marks. */
const SECTION_KEYS: Record<string, (keyof BrandData)[]> = {
  identity: ['name', 'also_known_as', 'tagline', 'mission', 'pillars', 'audience'],
  people: ['speakers'],
  voice: ['voice', 'do', 'dont', 'phrases', 'avoid_words'],
  scripture: ['scripture_rule', 'language'],
  social: ['greeting', 'sign_off', 'emoji', 'hashtags'],
  platforms: ['platforms'],
  service: ['service'],
  fixes: ['misheard'],
  examples: ['examples'],
}

export function BrandScreen() {
  const { me, go } = useStore()
  const state = useLoad(() => api.brand())
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const data = state.data
  const at = (iso: string | null) => (iso ? `${dateShort(iso, tz)}, ${timeOf(iso, tz)}` : '')
  const start = () => run(async () => { await api.startBrand(); await state.reload() })

  return (
    <>
      <PageHead eyebrow="Brand voice" title="How we sound">
        <button className="btn sm quiet" onClick={() => go(me.permissions.includes('addons.manage') ? 'addons' : 'content')}>Done</button>
      </PageHead>
      <p className="lede" style={{ marginBottom: 4 }}>
        Written down once. Every AI draft follows the approved version: titles, descriptions and clip captions. AI never approves it, and a draft changes nothing until a person does.
      </p>
      {state.error && <Notice tone="bad">{state.error}</Notice>}
      {!data ? <Skeleton rows={3} /> : (
        <>
          {!data.approved && !data.draft && (
            <Empty icon="spark" title="No brand voice yet"
              action={data.can.edit ? <button className="btn primary" disabled={busy} onClick={start}>Start your brand voice</button> : undefined}>
              Drafts use plain defaults: warm and simple. Add your name, who preaches, how you sound and what to avoid.
            </Empty>
          )}

          {data.approved && !data.draft && (
            <div className="card pad stack-s">
              <div className="spread"><h2 className="h-card">Version {data.approved.rev} is in use</h2><Pill tone="ok">Approved</Pill></div>
              <span className="muted">Approved by {data.approved.approved_by ?? 'someone'} · {at(data.approved.approved_at)}</span>
              {data.can.edit && <div><button className="btn" disabled={busy} onClick={start}><Icon name="edit" size={18} />Change it</button></div>}
            </div>
          )}

          {data.draft && <DraftEditor key={`${data.draft.rev}:${data.draft.edits}`} state={data} onChanged={state.reload} />}

          {data.approved && !data.draft && <Readout data={data.approved.data} />}

          {(data.approved || data.draft) && (
            <Fold title="What drafts receive" sub={`The guide as the AI reads it${data.draft ? ', from the draft' : ''}`}>
              <pre className="prompt-preview">{data.preview}</pre>
            </Fold>
          )}

          {data.history.length > 0 && (
            <section className="stack-s">
              <p className="eyebrow">Versions</p>
              <div className="list">
                {data.history.map((v) => (
                  <div key={v.rev} className="row">
                    <Glyph name="history" tone={v.status === 'approved' ? 'ok' : ''} />
                    <span className="row-main"><span className="row-title">Version {v.rev}</span>
                      <span className="faint">Approved by {v.approved_by ?? 'someone'} · {at(v.approved_at)}</span></span>
                    <Pill tone={v.status === 'approved' ? 'ok' : ''}>{v.status === 'approved' ? 'In use' : 'Earlier'}</Pill>
                  </div>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </>
  )
}

function DraftEditor({ state, onChanged }: { state: BrandState; onChanged: () => Promise<void> }) {
  const draft = state.draft!
  const base = state.approved?.data
  const [f, setF] = useState<BrandData>(() => ({ ...state.defaults, ...draft.data }))
  const [dirty, setDirty] = useState(false)
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const { busy, run } = useDo()
  const editable = state.can.edit
  useEffect(() => {
    if (!dirty) return
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault() }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const set = (patch: Partial<BrandData>) => { setF((x) => ({ ...x, ...patch })); setDirty(true) }
  const changed = (section: string) => !!base && SECTION_KEYS[section].some((k) => JSON.stringify(f[k]) !== JSON.stringify(base[k]))
  const save = () => run(async () => { await api.saveBrand(f, draft.edits); setDirty(false); await onChanged() }, 'Draft saved')
  const approve = () => run(async () => { await api.approveBrand(draft.rev, draft.edits); await onChanged() }, `Version ${draft.rev} approved. New drafts use it.`)
  const discard = () => {
    if (!confirmDiscard) { setConfirmDiscard(true); return }
    void run(async () => { await api.discardBrand(); await onChanged() }, 'Draft discarded')
  }
  const speakers = f.speakers
  const setSpeaker = (i: number, patch: Partial<BrandSpeaker>) =>
    set({ speakers: speakers.map((s, j) => (j === i ? { ...s, ...patch } : patch.usual ? { ...s, usual: false } : s)) })

  return (
    <>
      <div className="card pad stack-s brand-bar">
        <div className="spread"><h2 className="h-card">Draft · version {draft.rev}</h2><Pill tone="warn">Not in use yet</Pill></div>
        <span className="muted">{state.approved ? `Version ${state.approved.rev} stays in use until this one is approved.` : 'Drafts use plain defaults until this is approved.'}</span>
        <div className="cluster" style={{ flexWrap: 'wrap' }}>
          {editable && <button className="btn" disabled={busy || !dirty} onClick={save}>{dirty ? 'Save draft' : 'Saved'}</button>}
          {state.can.approve && (
            <button className="btn primary" disabled={busy || dirty} onClick={approve} title={dirty ? 'Save your changes first' : undefined}>
              <Icon name="check" size={18} />Approve version {draft.rev}
            </button>
          )}
          {editable && <button className="btn sm quiet danger" disabled={busy} onClick={discard}>{confirmDiscard ? 'Tap again to discard' : 'Discard draft'}</button>}
        </div>
        {!state.can.approve && <span className="faint">An owner or admin approves it.</span>}
        {state.can.approve && dirty && <span className="faint">Save first: you approve exactly what's saved.</span>}
      </div>

      <Fold title="Identity" sub="Who we are" changed={changed('identity')} open>
        <Text label="Name" value={f.name} onChange={(name) => set({ name })} disabled={!editable} />
        <ListField label="Also known as" hint="Tribe of Fire, R.O.R.E." comma value={f.also_known_as} onChange={(also_known_as) => set({ also_known_as })} disabled={!editable} />
        <Text label="Tagline" value={f.tagline} onChange={(tagline) => set({ tagline })} disabled={!editable} />
        <Text label="Mission" value={f.mission} onChange={(mission) => set({ mission })} disabled={!editable} multiline />
        <ListField label="Pillars, one per line" value={f.pillars} onChange={(pillars) => set({ pillars })} disabled={!editable} />
        <Text label="Audience" hint="Members, people watching online, first-time visitors" value={f.audience} onChange={(audience) => set({ audience })} disabled={!editable} multiline />
      </Fold>

      <Fold title="People" sub="Who preaches" changed={changed('people')}>
        <span className="muted">Posts name the speaker the way you write it here. "Usually preaches" is used when a recording doesn't say who it was.</span>
        {speakers.map((s, i) => (
          <div key={i} className="ai-box stack-s">
            <div className="two">
              <Text label="Title" hint="Bishop" value={s.title} onChange={(title) => setSpeaker(i, { title })} disabled={!editable} />
              <Text label="Name" hint="Marlon Curtis" value={s.name} onChange={(name) => setSpeaker(i, { name })} disabled={!editable} />
            </div>
            <Text label="Called" hint={[s.title, s.name].filter(Boolean).join(' ') || 'Bishop Marlon Curtis'} value={s.refer_as} onChange={(refer_as) => setSpeaker(i, { refer_as })} disabled={!editable} />
            <div className="spread">
              <label className="check" style={{ flex: 1 }}><input type="checkbox" checked={s.usual} disabled={!editable} onChange={() => setSpeaker(i, { usual: !s.usual })} />Usually preaches</label>
              {editable && <button className="btn sm quiet danger" onClick={() => set({ speakers: speakers.filter((_, j) => j !== i) })}>Remove</button>}
            </div>
          </div>
        ))}
        {editable && speakers.length < 8 && (
          <div><button className="btn" onClick={() => set({ speakers: [...speakers, { name: '', title: '', refer_as: '', usual: speakers.length === 0 }] })}><Icon name="plus" size={18} />Add a speaker</button></div>
        )}
      </Fold>

      <Fold title="Voice" sub="How we sound, and what we never say" changed={changed('voice')}>
        <ListField label="Voice in a few words" hint="warm, direct, urgent" comma value={f.voice} onChange={(voice) => set({ voice })} disabled={!editable} />
        <ListField label="Do, one per line" value={f.do} onChange={(d) => set({ do: d })} disabled={!editable} />
        <ListField label="Don't, one per line" value={f.dont} onChange={(dont) => set({ dont })} disabled={!editable} />
        <ListField label="Phrases we use, one per line" hint={'this last hour\nthe deep things of God'} value={f.phrases} onChange={(phrases) => set({ phrases })} disabled={!editable} />
        <ListField label="Words to avoid" hint="amazing, epic" comma value={f.avoid_words} onChange={(avoid_words) => set({ avoid_words })} disabled={!editable} />
        <span className="faint">A draft that still uses one of these gets a note for the person reviewing it.</span>
      </Fold>

      <Fold title="Scripture and language" changed={changed('scripture')}>
        <Text label="Scripture" hint="Quote scripture as it was read aloud, with the reference" value={f.scripture_rule} onChange={(scripture_rule) => set({ scripture_rule })} disabled={!editable} multiline />
        <Text label="Language" hint="Leave empty to write in the recording's language" value={f.language} onChange={(language) => set({ language })} disabled={!editable} />
      </Fold>

      <Fold title="Social posts" sub="Greeting, sign-off, emoji, hashtags" changed={changed('social')}>
        <Text label="Greeting" hint="Peace be unto you" value={f.greeting} onChange={(greeting) => set({ greeting })} disabled={!editable} />
        <Text label="Sign-off" hint="Shalom, Tribe of Fire." value={f.sign_off} onChange={(sign_off) => set({ sign_off })} disabled={!editable} />
        <Choice label="Emoji" value={f.emoji} disabled={!editable} onChange={(emoji) => set({ emoji })} options={[['none', 'None'], ['sparing', 'One at most'], ['free', 'Welcome']]} />
        <Choice label="Hashtags" value={f.hashtags.policy} disabled={!editable} onChange={(policy) => set({ hashtags: { ...f.hashtags, policy } })} options={[['none', 'None'], ['few', '1 to 3'], ['always', 'Always']]} />
        {f.hashtags.policy !== 'none' && <ListField label="Our hashtags" hint="#TribeOfFire, #RORE" comma value={f.hashtags.tags} onChange={(tags) => set({ hashtags: { ...f.hashtags, tags } })} disabled={!editable} />}
      </Fold>

      <Fold title="Per platform" sub="Anything special for one place" changed={changed('platforms')}>
        {(Object.keys(PLATFORM_LABEL) as BrandPlatform[]).map((p) => (
          <Text key={p} label={PLATFORM_LABEL[p]} multiline hint={PLATFORM_HINT[p]} value={f.platforms[p]} onChange={(v) => set({ platforms: { ...f.platforms, [p]: v } })} disabled={!editable} />
        ))}
      </Fold>

      <Fold title="Service structure" sub="What's around the message" changed={changed('service')}>
        <span className="muted">Clips come from the message only. Nothing from the opening becomes a clip.</span>
        <label className="field"><span>Opening to leave out, in minutes</span>
          <input className="input" type="number" inputMode="decimal" min={0} max={15} step={0.5} disabled={!editable}
            value={f.service.opening_min || ''} placeholder="0" onChange={(e) => set({ service: { ...f.service, opening_min: Number(e.target.value) || 0 } })} /></label>
        <Text label="How the message usually ends" hint="A call to repentance with Acts 2:38" value={f.service.closing}
          onChange={(closing) => set({ service: { ...f.service, closing } })} disabled={!editable} />
      </Fold>

      <Fold title="Transcript fixes" sub="Words the transcript gets wrong" changed={changed('fixes')}>
        <span className="muted">Drafts are told what was really said, so a misheard name is written correctly in posts.</span>
        {f.misheard.map((x, i) => (
          <div key={i} className="two fix">
            <Text label="Heard as" hint="Trabaphire" value={x.heard} onChange={(heard) => set({ misheard: f.misheard.map((y, j) => (j === i ? { ...y, heard } : y)) })} disabled={!editable} />
            <Text label="Really said" hint="Tribe of Fire" value={x.correct} onChange={(correct) => set({ misheard: f.misheard.map((y, j) => (j === i ? { ...y, correct } : y)) })} disabled={!editable} />
            {editable && <button className="icon-btn" aria-label="Remove this fix" onClick={() => set({ misheard: f.misheard.filter((_, j) => j !== i) })}><Icon name="x" size={18} /></button>}
          </div>
        ))}
        {editable && f.misheard.length < 40 && (
          <div><button className="btn" onClick={() => set({ misheard: [...f.misheard, { heard: '', correct: '' }] })}><Icon name="plus" size={18} />Add a fix</button></div>
        )}
      </Fold>

      <Fold title="Examples" sub="Posts that sound like us" changed={changed('examples')}>
        <span className="muted">Up to four. The AI copies the feel, never the words.</span>
        {f.examples.map((x, i) => (
          <div key={i} className="ai-box stack-s">
            <label className="field"><span>Where</span>
              <select className="select" disabled={!editable} value={x.platform} onChange={(e) => set({ examples: f.examples.map((y, j) => (j === i ? { ...y, platform: e.target.value } : y)) })}>
                {(Object.keys(PLATFORM_LABEL) as BrandPlatform[]).map((p) => <option key={p} value={p}>{PLATFORM_LABEL[p]}</option>)}
              </select></label>
            <Text label="Text" multiline value={x.text} onChange={(text) => set({ examples: f.examples.map((y, j) => (j === i ? { ...y, text } : y)) })} disabled={!editable} />
            {editable && <div><button className="btn sm quiet danger" onClick={() => set({ examples: f.examples.filter((_, j) => j !== i) })}>Remove</button></div>}
          </div>
        ))}
        {editable && f.examples.length < 4 && (
          <div><button className="btn" onClick={() => set({ examples: [...f.examples, { platform: 'facebook', text: '' }] })}><Icon name="plus" size={18} />Add an example</button></div>
        )}
      </Fold>

      {editable && dirty && (
        <div className="savebar" role="status">
          <span className="row-main"><strong>Unsaved changes</strong><span className="faint">Save, then approve what you saved.</span></span>
          <button className="btn primary sm" disabled={busy} onClick={save}>Save draft</button>
        </div>
      )}
    </>
  )
}

/** The approved version, read-only and compact. */
function Readout({ data }: { data: BrandData }) {
  const rows: [string, string][] = [
    ['Name', [data.name, ...data.also_known_as].filter(Boolean).join(' · ')],
    ['Pillars', data.pillars.join(' · ')],
    ['Speakers', data.speakers.map((s) => (s.refer_as || [s.title, s.name].filter(Boolean).join(' ')) + (s.usual ? ' (usually)' : '')).join(', ')],
    ['Voice', data.voice.join(', ')],
    ['Avoid', data.avoid_words.join(', ')],
    ['Sign-off', data.sign_off],
    ['Service', [data.service.opening_min ? `Leave out the first ${data.service.opening_min} min` : '', data.service.closing ? `Ends with ${data.service.closing}` : ''].filter(Boolean).join(' · ')],
    ['Fixes', data.misheard.filter((m) => m.heard && m.correct).map((m) => `${m.heard} → ${m.correct}`).join(', ')],
  ]
  return (
    <div className="list">
      {rows.filter(([, v]) => v).map(([k, v]) => (
        <div key={k} className="row readout"><span className="faint">{k}</span><span className="row-main">{v}</span></div>
      ))}
    </div>
  )
}

function Fold({ title, sub, changed, open, children }: { title: string; sub?: string; changed?: boolean; open?: boolean; children: ReactNode }) {
  return (
    <details className="card fold" open={open}>
      <summary className="row">
        <span className="row-main"><span className="row-title">{title}</span>{sub && <span className="faint">{sub}</span>}</span>
        {changed && <Pill tone="gold">Changed</Pill>}
        <span className="chev"><Icon name="chevron" size={20} /></span>
      </summary>
      <div className="fold-body stack">{children}</div>
    </details>
  )
}

function Choice<T extends string>({ label, value, options, onChange, disabled }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void; disabled?: boolean }) {
  return (
    <div className="field"><span>{label}</span>
      <div><div className="seg" role="group" aria-label={label}>
        {options.map(([k, l]) => <button key={k} type="button" disabled={disabled} aria-pressed={value === k} onClick={() => onChange(k)}>{l}</button>)}
      </div></div>
    </div>
  )
}

function Text({ label, value, onChange, hint, multiline, disabled }: { label: string; value: string; onChange: (v: string) => void; hint?: string; multiline?: boolean; disabled?: boolean }) {
  return (
    <label className="field"><span>{label}</span>
      {multiline
        ? <textarea className="textarea" rows={2} style={{ minHeight: 76 }} disabled={disabled} value={value} placeholder={hint} onChange={(e) => onChange(e.target.value)} />
        : <input className="input" disabled={disabled} value={value} placeholder={hint} onChange={(e) => onChange(e.target.value)} />}
    </label>
  )
}

/** A list edited as text: one item per line, or separated by commas. Keeps what was typed as typed. */
function ListField({ label, value, onChange, hint, comma, disabled }: { label: string; value: string[]; onChange: (v: string[]) => void; hint?: string; comma?: boolean; disabled?: boolean }) {
  const [text, setText] = useState(value.join(comma ? ', ' : '\n'))
  const update = (t: string) => { setText(t); onChange(t.split(comma ? ',' : '\n').map((x) => x.trim()).filter(Boolean)) }
  return (
    <label className="field"><span>{label}</span>
      {comma
        ? <input className="input" disabled={disabled} value={text} placeholder={hint} onChange={(e) => update(e.target.value)} />
        : <textarea className="textarea" rows={3} style={{ minHeight: 96 }} disabled={disabled} value={text} placeholder={hint} onChange={(e) => update(e.target.value)} />}
    </label>
  )
}
