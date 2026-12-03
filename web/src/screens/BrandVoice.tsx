import { useState, type ReactNode } from 'react'
import { useUnsaved } from '../nav'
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
  who: ['name', 'also_known_as', 'tagline', 'mission', 'pillars', 'audience', 'speakers', 'scripture_rule', 'language', 'avoid_words', 'service', 'misheard'],
  sound: ['tone', 'voice', 'do', 'dont', 'phrases', 'greeting', 'sign_off', 'emoji', 'hashtags'],
  channel: ['platforms'],
  examples: ['examples'],
  learned: ['learned', 'not_like_us'],
}

/** The shape of a social post under the draft's rules, live as it is edited. Mirrors the server's sample_post. */
function sampleOf(f: BrandData): string {
  const w = (k: 'casual' | 'detail' | 'energy') => ({
    casual: ['very formal', 'fairly formal', '', 'fairly casual', 'very casual'], detail: ['very short', 'short', '', 'fairly detailed', 'detailed'], energy: ['quiet and reverent', 'calm and reverent', '', 'fairly energetic', 'energetic'],
  }[k][f.tone?.[k] ?? 2])
  const tone = (['casual', 'detail', 'energy'] as const).map(w).filter(Boolean).join('; ')
  const lines: string[] = []
  if (f.greeting) lines.push(f.greeting)
  lines.push(`[the post's own words, ${tone || 'in a balanced tone'}]${f.emoji !== 'none' ? ' 🙏' : ''}`)
  if (f.sign_off) lines.push(f.sign_off)
  if (f.hashtags.policy !== 'none' && f.hashtags.tags.length) lines.push(f.hashtags.tags.slice(0, f.hashtags.policy === 'few' ? 3 : 4).join(' '))
  return lines.join('\n\n')
}

export function BrandScreen() {
  const { me } = useStore()
  const state = useLoad(() => api.brand())
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const data = state.data
  const at = (iso: string | null) => (iso ? `${dateShort(iso, tz)}, ${timeOf(iso, tz)}` : '')
  const start = () => run(async () => { await api.startBrand(); await state.reload() })

  return (
    <>
      <PageHead title="Brand voice" lede="How posts should sound, written down once. Every AI draft follows the approved version. AI never approves it, and a draft changes nothing until a person does." />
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
  const [f, setF] = useState<BrandData>(() => ({ ...state.defaults, ...draft.data, tone: { ...state.defaults.tone, ...draft.data.tone } }))
  const [dirty, setDirty] = useState(false)
  const [confirmDiscard, setConfirmDiscard] = useState(false)
  const { busy, run } = useDo()
  const editable = state.can.edit
  useUnsaved(dirty)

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

      <div className="card pad stack-s">
        <div className="spread"><h2 className="h-card">Sample post</h2><span className="faint">Changes as you type</span></div>
        <pre className="prompt-preview sample">{sampleOf(f)}</pre>
        <span className="faint">This shows the greeting, sign-off, emoji and hashtags your rules add. The words come from each service.</span>
      </div>

      <Fold title="Who we are" sub="Names, speakers, scripture, words to avoid, transcript fixes" changed={changed('who')} open>
        <Text label="Name" value={f.name} onChange={(name) => set({ name })} disabled={!editable} />
        <Chips label="Also known as" hint="Add a name and press Enter" value={f.also_known_as} onChange={(also_known_as) => set({ also_known_as })} disabled={!editable} max={5} />
        <Text label="Tagline" value={f.tagline} onChange={(tagline) => set({ tagline })} disabled={!editable} />
        <Text label="Mission" value={f.mission} onChange={(mission) => set({ mission })} disabled={!editable} multiline />
        <Chips label="Pillars" value={f.pillars} onChange={(pillars) => set({ pillars })} disabled={!editable} max={6} />
        <Text label="Audience" hint="Members, people watching online, first-time visitors" value={f.audience} onChange={(audience) => set({ audience })} disabled={!editable} multiline />

        <p className="eyebrow">Speakers</p>
        <span className="muted">Posts name the speaker the way you write it here. "Usually preaches" is used when a recording doesn't say who it was.</span>
        {speakers.map((s, i) => (
          <div key={i} className="ai-box stack-s">
            <div className="two">
              <Text label="Title" hint="Pastor" value={s.title} onChange={(title) => setSpeaker(i, { title })} disabled={!editable} />
              <Text label="Name" hint="Marlon Curtis" value={s.name} onChange={(name) => setSpeaker(i, { name })} disabled={!editable} />
            </div>
            <Text label="Called" hint={[s.title, s.name].filter(Boolean).join(' ') || 'Pastor Jane Smith'} value={s.refer_as} onChange={(refer_as) => setSpeaker(i, { refer_as })} disabled={!editable} />
            <div className="spread">
              <label className="check" style={{ flex: 1 }}><input type="checkbox" checked={s.usual} disabled={!editable} onChange={() => setSpeaker(i, { usual: !s.usual })} />Usually preaches</label>
              {editable && <button className="btn sm quiet danger" onClick={() => set({ speakers: speakers.filter((_, j) => j !== i) })}>Remove</button>}
            </div>
          </div>
        ))}
        {editable && speakers.length < 8 && (
          <div><button className="btn" onClick={() => set({ speakers: [...speakers, { name: '', title: '', refer_as: '', usual: speakers.length === 0 }] })}><Icon name="plus" size={18} />Add a speaker</button></div>
        )}

        <p className="eyebrow">Scripture and language</p>
        <Text label="Scripture" hint="Quote scripture as it was read aloud, with the reference" value={f.scripture_rule} onChange={(scripture_rule) => set({ scripture_rule })} disabled={!editable} multiline />
        <Text label="Language" hint="Leave empty to write in the recording's language" value={f.language} onChange={(language) => set({ language })} disabled={!editable} />

        <p className="eyebrow">Words to avoid</p>
        <Chips label="Never use" hint="amazing, epic" value={f.avoid_words} onChange={(avoid_words) => set({ avoid_words })} disabled={!editable} max={30} />
        <span className="faint">A draft that still uses one of these gets a note for the person reviewing it.</span>

        <p className="eyebrow">Around the message</p>
        <span className="muted">Clips come from the message only. Nothing from the opening becomes a clip.</span>
        <label className="field"><span>Opening to leave out, in minutes</span>
          <input className="input" type="number" inputMode="decimal" min={0} max={15} step={0.5} disabled={!editable}
            value={f.service.opening_min || ''} placeholder="0" onChange={(e) => set({ service: { ...f.service, opening_min: Number(e.target.value) || 0 } })} /></label>
        <Text label="How the message usually ends" hint="A call to repentance with Acts 2:38" value={f.service.closing}
          onChange={(closing) => set({ service: { ...f.service, closing } })} disabled={!editable} />

        <p className="eyebrow">Transcript fixes</p>
        <span className="muted">Drafts are told what was really said, so a misheard name is written correctly in posts.</span>
        {f.misheard.map((x, i) => (
          <div key={i} className="two fix">
            <Text label="Heard as" hint="Trabaphire" value={x.heard} onChange={(heard) => set({ misheard: f.misheard.map((y, j) => (j === i ? { ...y, heard } : y)) })} disabled={!editable} />
            <Text label="Really said" hint="Tribe of Fire" value={x.correct} onChange={(correct) => set({ misheard: f.misheard.map((y, j) => (j === i ? { ...y, correct } : y)) })} disabled={!editable} />
            {editable && <button className="icon-btn" aria-label="Remove this fix" onClick={() => set({ misheard: f.misheard.filter((_, j) => j !== i) })}><Icon name="x" size={18} /></button>}
          </div>
        ))}
        {editable && f.misheard.length < 80 && (
          <div><button className="btn" onClick={() => set({ misheard: [...f.misheard, { heard: '', correct: '' }] })}><Icon name="plus" size={18} />Add a fix</button></div>
        )}
      </Fold>

      <Fold title="How we sound" sub="Tone, do and don't, sign-off, emoji and hashtags" changed={changed('sound')} open>
        <Slider label="Formal" other="Casual" value={f.tone.casual} onChange={(casual) => set({ tone: { ...f.tone, casual } })} disabled={!editable} />
        <Slider label="Short" other="Detailed" value={f.tone.detail} onChange={(detail) => set({ tone: { ...f.tone, detail } })} disabled={!editable} />
        <Slider label="Reverent" other="Energetic" value={f.tone.energy} onChange={(energy) => set({ tone: { ...f.tone, energy } })} disabled={!editable} />
        <Chips label="Voice in a few words" hint="warm, direct, urgent" value={f.voice} onChange={(voice) => set({ voice })} disabled={!editable} max={8} />
        <ListField label="Do, one per line" value={f.do} onChange={(d) => set({ do: d })} disabled={!editable} />
        <ListField label="Don't, one per line" value={f.dont} onChange={(dont) => set({ dont })} disabled={!editable} />
        <Chips label="Phrases we use" hint="this last hour" value={f.phrases} onChange={(phrases) => set({ phrases })} disabled={!editable} max={12} />
        <Text label="Greeting" hint="Peace be unto you" value={f.greeting} onChange={(greeting) => set({ greeting })} disabled={!editable} />
        <Text label="Sign-off" hint="Shalom, Tribe of Fire." value={f.sign_off} onChange={(sign_off) => set({ sign_off })} disabled={!editable} />
        <Choice label="Emoji" value={f.emoji} disabled={!editable} onChange={(emoji) => set({ emoji })} options={[['none', 'None'], ['sparing', 'One at most'], ['free', 'Welcome']]} />
        <Choice label="Hashtags" value={f.hashtags.policy} disabled={!editable} onChange={(policy) => set({ hashtags: { ...f.hashtags, policy } })} options={[['none', 'None'], ['few', '1 to 3'], ['always', 'Always']]} />
        {f.hashtags.policy !== 'none' && <Chips label="Our hashtags" hint="#TribeOfFire" value={f.hashtags.tags} onChange={(tags) => set({ hashtags: { ...f.hashtags, tags } })} disabled={!editable} max={15} />}
      </Fold>

      <Fold title="Per channel" sub="One line for each place. Empty means the voice above" changed={changed('channel')}>
        {(Object.keys(PLATFORM_LABEL) as BrandPlatform[]).map((p) => (
          <Text key={p} label={PLATFORM_LABEL[p]} hint={PLATFORM_HINT[p]} value={f.platforms[p]} onChange={(v) => set({ platforms: { ...f.platforms, [p]: v } })} disabled={!editable} />
        ))}
      </Fold>

      <Fold title="Examples" sub="Posts that sound like us" changed={changed('examples')}>
        <span className="muted">Up to four. The AI copies the feel, never the words. A post you like in Posts can be added here with one tap.</span>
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

      <Fold title="Learned from your edits" sub="Rules from changes people made, and drafts that didn't sound like us" changed={changed('learned')}>
        {(f.learned ?? []).length === 0 && (f.not_like_us ?? []).length === 0 && <p className="faint" style={{ margin: 0 }}>Nothing yet. When someone changes a draft urPost wrote, the post offers what it noticed (“You shortened this. Keep posts short?”), and a thumbs-down keeps a draft as “doesn't sound like us”. Both land here in the draft for an Admin to approve.</p>}
        {(f.learned ?? []).length > 0 && (
          <div className="stack-s"><span className="eyebrow">Rules</span>
            <div className="list">
              {f.learned.map((x, i) => (
                <div className="row" key={x} style={{ minHeight: 0, padding: '8px 14px' }}>
                  <span className="row-main">{x}</span>
                  {editable && <button className="icon-btn" aria-label={`Remove “${x}”`} onClick={() => set({ learned: f.learned.filter((_, j) => j !== i) })}><Icon name="x" size={18} /></button>}
                </div>
              ))}
            </div>
          </div>
        )}
        {(f.not_like_us ?? []).length > 0 && (
          <div className="stack-s"><span className="eyebrow">Doesn't sound like us</span>
            <div className="list">
              {f.not_like_us.map((x, i) => (
                <div className="row" key={i} style={{ minHeight: 0, padding: '10px 14px', alignItems: 'flex-start' }}>
                  <span className="row-main">
                    <span className="muted" style={{ overflowWrap: 'anywhere' }}>“{x.text.length > 220 ? `${x.text.slice(0, 220)}…` : x.text}”</span>
                    <span className="faint">{[PLATFORM_LABEL[x.platform as keyof typeof PLATFORM_LABEL] ?? x.platform, x.why].filter(Boolean).join(' · ')}</span>
                  </span>
                  {editable && <button className="icon-btn" aria-label="Remove" onClick={() => set({ not_like_us: f.not_like_us.filter((_, j) => j !== i) })}><Icon name="x" size={18} /></button>}
                </div>
              ))}
            </div>
          </div>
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


/** A list as chips: type and press Enter (or comma) to add, tap a chip to remove it. */
function Chips({ label, value, onChange, hint, disabled, max = 12 }: { label: string; value: string[]; onChange: (v: string[]) => void; hint?: string; disabled?: boolean; max?: number }) {
  const [text, setText] = useState('')
  const add = () => {
    const t = text.trim().replace(/,$/, '').trim()
    if (t && !value.some((v) => v.toLowerCase() === t.toLowerCase()) && value.length < max) onChange([...value, t])
    setText('')
  }
  return (
    <div className="field"><span>{label}</span>
      <div className="chips">
        {value.map((v) => (
          <button key={v} type="button" className="chip-x" disabled={disabled} aria-label={`Remove ${v}`} onClick={() => onChange(value.filter((x) => x !== v))}>{v}<Icon name="x" size={14} /></button>
        ))}
        {!disabled && value.length < max && (
          <input className="chip-input" value={text} placeholder={value.length ? 'Add another' : hint} aria-label={`Add to ${label}`}
            onChange={(e) => (e.target.value.endsWith(',') ? (setText(e.target.value), add()) : setText(e.target.value))}
            onKeyDown={(e) => { if (e.key === 'Enter') { e.preventDefault(); add() } if (e.key === 'Backspace' && !text && value.length) onChange(value.slice(0, -1)) }}
            onBlur={add} />
        )}
      </div>
    </div>
  )
}

/** Five steps between two poles; the middle is "balanced" and adds nothing to the prompt. */
function Slider({ label, other, value, onChange, disabled }: { label: string; other: string; value: number; onChange: (v: number) => void; disabled?: boolean }) {
  return (
    <div className="field"><span className="spread"><span>{label}</span><span>{other}</span></span>
      <input type="range" min={0} max={4} step={1} value={value} disabled={disabled} aria-label={`${label} to ${other}`} onChange={(e) => onChange(Number(e.target.value))} />
    </div>
  )
}
