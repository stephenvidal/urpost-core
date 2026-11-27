import { useState } from 'react'
import { api, type AskView } from '../api'
import { ModelPicker } from './ModelPicker'
import { Field, PageHead, Section, Skeleton, useDo, useLoad } from '../ui'

export function AskAiScreen() {
  const v = useLoad(() => api.askAi())
  const { busy, run } = useDo()
  return (
    <>
      <PageHead title="Ask urPost" lede="The AI that turns a typed sentence into a plan you approve. Your own key, with a monthly spending limit." />
      {!v.data ? <Skeleton rows={2} height={120} /> : <Form key={v.data.key_tail + v.data.provider + v.data.model + v.data.base_url} d={v.data} busy={busy}
        onSave={(b) => run(async () => { await api.saveAskAi(b); await v.reload() }, 'Saved')}
        onRemove={() => { if (window.confirm('Remove the AI key? Ask will go back to search only.')) void run(async () => { await api.removeAskKey(); await v.reload() }, 'Key removed') }} />}
    </>
  )
}

function Form({ d, busy, onSave, onRemove }: { d: AskView; busy: boolean; onSave: (b: Parameters<typeof api.saveAskAi>[0]) => Promise<unknown>; onRemove: () => void }) {
  const [f, setF] = useState({ provider: d.provider, key: '', base: d.base_url, model: d.model, cap: String(d.monthly_cap), rin: String(d.rate_in), rout: String(d.rate_out) })
  const pct = d.monthly_cap > 0 ? Math.min(100, (d.spent / d.monthly_cap) * 100) : 100
  return (
    <>
      <Section title="This month">
        <p className="muted">${d.spent.toFixed(2)} of ${d.monthly_cap.toFixed(2)} used over {d.calls} {d.calls === 1 ? 'question' : 'questions'}. This is an estimate from the tokens the service reports, not your bill. At the limit Ask goes back to search only until next month.</p>
        <div className="meter" role="img" aria-label={`${Math.round(pct)}% of the limit used`}><span style={{ width: `${pct}%` }} /></div>
      </Section>
      <Section title="AI service">
        <p className="muted">Ask turns your sentence into a plan with your own account. It only suggests: you tap Do it, and everything can be undone. {d.configured ? `Saved: key ending ${d.key_tail}.` : 'No key saved yet.'} The key is kept sealed and never shown again.</p>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void onSave({ provider: f.provider, api_key: f.key, base_url: f.base, model: f.model, monthly_cap: Number(f.cap), rate_in: Number(f.rin), rate_out: Number(f.rout) }) }}>
          <Field label="Service"><select className="select" value={f.provider} onChange={(e) => setF({ ...f, provider: e.target.value, base: '', model: '' })}>
            <option value="anthropic">Anthropic (Claude)</option><option value="openai">OpenAI</option><option value="compatible">Other (OpenAI-compatible)</option>
          </select></Field>
          <Field label={d.configured ? 'Key (leave empty to keep)' : 'Key'}><input className="input" type="password" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} autoComplete="new-password" /></Field>
          <Field label="Service address"><input className="input" value={f.base} onChange={(e) => setF({ ...f, base: e.target.value })} placeholder={f.provider === 'anthropic' ? 'https://api.anthropic.com' : 'https://api.openai.com/v1'} autoComplete="off" /></Field>
          <ModelPicker value={f.model} onChange={(model) => setF({ ...f, model })} ready={!!f.key || d.configured}
            body={{ provider: f.provider, api_key: f.key, base_url: f.base }} listModels={api.askModels} test={api.testAsk} />
          <Field label="Monthly limit, in US dollars"><input className="input" type="number" min={0} max={500} step={0.5} value={f.cap} onChange={(e) => setF({ ...f, cap: e.target.value })} /></Field>
          <div className="cluster">
            <Field label="Price in, $ per million tokens"><input className="input" type="number" min={0} step={0.1} value={f.rin} onChange={(e) => setF({ ...f, rin: e.target.value })} /></Field>
            <Field label="Price out, $ per million tokens"><input className="input" type="number" min={0} step={0.1} value={f.rout} onChange={(e) => setF({ ...f, rout: e.target.value })} /></Field>
          </div>
          <div className="cluster">
            <button className="btn primary" disabled={busy}>Save</button>
            {d.configured && <button type="button" className="btn quiet danger" disabled={busy} onClick={onRemove}>Remove the key</button>}
          </div>
        </form>
      </Section>
    </>
  )
}
