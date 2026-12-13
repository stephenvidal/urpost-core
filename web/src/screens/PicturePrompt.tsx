import { useState } from 'react'
import { api, type PictureSuggestion, type PictureView } from '../api'
import { Field, Icon, Notice } from '../ui'

type Draft = { text: string; brand: boolean; pending?: boolean; suggestion?: PictureSuggestion }
export const blankPicturePrompt: Draft = { text: '', brand: false }

function promptFields(draft: Draft, settings: PictureView | null) {
  const prompt = draft.text.trim()
  const use_brand_colors = draft.brand && !!settings?.brand_rule
  const expected_rules = [settings?.rules, use_brand_colors && settings?.brand_rule].filter(Boolean).join('\n')
  return { prompt, use_brand_colors, expected_rules }
}

export function pictureRequest(draft: Draft, settings: PictureView | null, shape: string, count: number) {
  if (draft.pending || draft.suggestion) throw new Error('Accept or decline the suggestion first.')
  return { ...promptFields(draft, settings), shape, count }
}

export function canGenerate(draft: Draft, settings: PictureView | null, count: number) {
  return !draft.pending && !draft.suggestion && !!settings?.configured && typeof settings.rules === 'string' &&
    draft.text.trim().length >= 3 && settings.used + count <= settings.monthly_cap
}

/** The original stays in memory, unmodified, while the writer reviews a suggestion in the same field. */
export function PicturePrompt({ value, change, settings, busy, words }: {
  value: Draft; change: (next: Draft) => void; settings: PictureView | null; busy: boolean; words?: string
}) {
  const [error, setError] = useState('')
  const proposal = value.suggestion
  const locked = busy || value.pending
  const text = proposal?.prompt ?? value.text
  const { expected_rules } = promptFields(value, settings)
  const update = (next: Draft) => { setError(''); change(next) }
  const edit = (next: string) => update(proposal
    ? { ...value, suggestion: { ...proposal, prompt: next } }
    : { ...value, text: next })
  const enhance = async () => {
    if (locked || proposal || value.text.trim().length < 3 || !settings?.writing_model) return
    update({ ...value, pending: true })
    try {
      const suggestion = await api.enhancePicturePrompt(promptFields(value, settings))
      change({ ...value, suggestion })
    } catch (e) {
      change(value)
      setError(e instanceof Error ? e.message : 'Could not enhance this prompt. Your original is unchanged.')
    }
  }
  return <div className="stack-s picture-prompt">
    <Field label="Image prompt">
      <textarea className="textarea mid" rows={proposal ? 5 : 3} maxLength={600} value={text} disabled={locked}
        onChange={e => edit(e.target.value)} placeholder="Describe the picture you want" />
    </Field>
    {proposal ? <div className="picture-review stack-s">
      <div className="spread">
        <strong className="cluster" role="status"><Icon name="spark" size={16} />Review suggestion</strong>
        <span className="faint">{window.__URPOST_DEMO__ ? 'Demo · No charge' : proposal.usage.model + ' · ~$' + proposal.usage.cost.toFixed(4)}</span>
      </div>
      <p className="muted">Edit the suggestion above. Decline to restore your original wording.</p>
      <details><summary>Original prompt</summary><div className="picture-prompt-text" dir="auto">{value.text}</div></details>
      <div className="cluster">
        <button type="button" className="btn sm primary" disabled={busy || text.trim().length < 3 || text.length > 600}
          onClick={() => update({ text, brand: value.brand })}><Icon name="check" size={16} />Accept</button>
        <button type="button" className="btn sm" disabled={busy} onClick={() => update({ text: value.text, brand: value.brand })}>Decline</button>
      </div>
    </div> : <>
      <div className="cluster">
        <button type="button" className="btn sm" disabled={locked || !settings?.writing_model || text.trim().length < 3} onClick={() => void enhance()}>
          <Icon name="spark" size={16} />{value.pending ? 'Enhancing…' : 'Enhance prompt'}</button>
        {words?.trim() && !text.trim() && <button type="button" className="link-btn" disabled={locked} onClick={() => edit(words.trim())}>Use the words above as my prompt</button>}
      </div>
      {settings && <span className="faint" role="status">{!settings.writing_model ? 'Set up Writing in AI providers to enhance prompts.' :
        window.__URPOST_DEMO__ ? 'Demo suggestions only. Image generation is off.' : 'Enhancing uses the writing allowance. No image is generated.'}</span>}
    </>}
    {error && <Notice tone="warn">{error}</Notice>}
    {settings?.brand_rule && <label className="check"><input type="checkbox" checked={value.brand} disabled={locked || !!proposal}
      onChange={e => update({ ...value, brand: e.target.checked })} />Use saved brand colours</label>}
    {settings && <details className="workspace-fold">
      <summary><Icon name="eye" size={16} />Preview exact prompt</summary>
      {text.trim() ? <div className="picture-prompt-text" dir="auto">{[text.trim(), expected_rules].filter(Boolean).join('\n\n')}</div> :
        <p className="muted">{expected_rules ? 'Enter a prompt. These guidelines will be added.' : 'Only the words you enter will be sent.'}</p>}
      {!text.trim() && expected_rules && <div className="picture-prompt-text" dir="auto">{expected_rules}</div>}
      <p className="faint">{window.__URPOST_DEMO__ ? 'Preview only in this demo. No image service is called.' :
        settings.configured ? 'Image model · ' + settings.model : 'Connect a picture service to generate images.'}</p>
    </details>}
  </div>
}
