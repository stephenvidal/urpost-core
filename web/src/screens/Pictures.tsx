import { useState } from 'react'
import { api, type PictureView } from '../api'
import { ModelPicker } from './ModelPicker'
import { Field, Notice, PageHead, Section, Skeleton, useDo, useLoad } from '../ui'

export function PicturesScreen() {
  const v = useLoad(() => api.pictures())
  const { busy, run } = useDo()
  return (
    <>
      <PageHead title="AI pictures" lede="The service that makes backgrounds for thumbnails and posts. Your own key, a monthly limit, and an option for no faces." />
      {!v.data ? <Skeleton rows={2} height={120} /> : <Form key={v.data.key_tail + v.data.model + v.data.base_url} d={v.data} busy={busy}
        onSave={(b) => run(async () => { await api.savePictures(b); await v.reload() }, 'Saved')}
        onRemove={() => { if (window.confirm('Remove the picture service key? Pictures already made stay in the library.')) void run(async () => { await api.removePictureKey(); await v.reload() }, 'Key removed') }} />}
    </>
  )
}

function Form({ d, busy, onSave, onRemove }: { d: PictureView; busy: boolean; onSave: (b: Parameters<typeof api.savePictures>[0]) => Promise<unknown>; onRemove: () => void }) {
  const [f, setF] = useState({ key: '', base: d.base_url, model: d.model, cap: String(d.monthly_cap) })
  return (
    <>
      <Section title="Picture service">
        <p className="muted">urPost makes backgrounds with your own account at an image service that speaks the OpenAI picture API. {d.configured ? `Saved: key ending ${d.key_tail}.` : 'No key saved yet.'} The key is kept sealed and never shown again.</p>
        <form className="stack" onSubmit={(e) => { e.preventDefault(); void onSave({ api_key: f.key, base_url: f.base, model: f.model, monthly_cap: Number(f.cap) }) }}>
          <Field label={d.configured ? 'Key (leave empty to keep)' : 'Key'}><input className="input" type="password" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} autoComplete="new-password" /></Field>
          <Field label="Service address"><input className="input" value={f.base} onChange={(e) => setF({ ...f, base: e.target.value })} autoComplete="off" /></Field>
          <ModelPicker value={f.model} onChange={(model) => setF({ ...f, model })} ready={!!f.key || d.configured}
            body={{ api_key: f.key, base_url: f.base }} listModels={api.pictureModels} test={api.testPictures} />
          <Field label="Pictures allowed each month"><input className="input" type="number" min={0} max={5000} value={f.cap} onChange={(e) => setF({ ...f, cap: e.target.value })} /></Field>
          <span className="faint">{d.used} made this month. When the limit is reached nothing more is made until next month or you raise it.</span>
          <div className="cluster">
            <button className="btn primary" disabled={busy}>Save</button>
            {d.configured && <button type="button" className="btn quiet danger" disabled={busy} onClick={onRemove}>Remove the key</button>}
          </div>
        </form>
      </Section>
      <Section title="People in pictures">
        <label className="row">
          <span className="row-main"><span className="row-title">Only backgrounds and typography</span><span className="faint">No faces, hands or crowds. Requests that ask for people are refused before anything is made.</span></span>
          <input type="checkbox" checked={d.no_faces} disabled={busy} onChange={(e) => void onSave({ no_faces: e.target.checked })} aria-label="Only backgrounds and typography" />
        </label>
        {!d.no_faces && <Notice>Pictures of people are allowed. They are marked "Generated" wherever they appear, and everything made is a draft a person approves before it goes out.</Notice>}
      </Section>
    </>
  )
}
