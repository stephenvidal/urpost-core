import { useState } from 'react'
import { api, can, type BrandKit, type Media } from '../api'
import { FONTS } from '../design/doc'
import { useStore } from '../store'
import { Field, Notice, PageHead, Section, Skeleton, useDo, useLoad } from '../ui'
import { LibraryScreen } from './Library'

type Tab = 'files' | 'brand'

/** Studio: where graphics come from. Files and designs, and the brand kit every template starts from. */
export function StudioScreen() {
  const [tab, setTab] = useState<Tab>('files')
  return (
    <>
      <div className="seg" aria-label="Studio" style={{ marginBottom: '1rem' }}>
        {([['files', 'Files and designs'], ['brand', 'Brand kit']] as [Tab, string][]).map(([k, l]) => (
          <button key={k} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === 'files' ? <LibraryScreen /> : <BrandKitPanel />}
    </>
  )
}

const COLORS: [keyof BrandKit['colors'], string, string][] = [
  ['primary', 'Main colour', 'Backgrounds and big panels'], ['dark', 'Dark', 'Shade behind text'],
  ['accent', 'Accent', 'Small highlights, like a rule or a label'], ['light', 'Light', 'Text on dark'],
]

function BrandKitPanel() {
  const { me } = useStore()
  const kit = useLoad(() => api.brandKit())
  const lib = useLoad(() => api.library())
  if (!kit.data) return <Skeleton rows={3} height={90} />
  return <KitForm key={kit.data.updated_at ?? 'new'} kit={kit.data} images={(lib.data ?? []).filter((m) => m.content_type.startsWith('image/') && !m.design_id)}
    edit={can(me, 'library.settings')} onSaved={kit.reload} />
}

function KitForm({ kit, images, edit, onSaved }: { kit: BrandKit; images: Media[]; edit: boolean; onSaved: () => void }) {
  const { busy, run } = useDo()
  const [c, setC] = useState(kit.colors)
  const [heading, setHeading] = useState(kit.heading_font)
  const [body, setBody] = useState(kit.body_font)
  const [logo, setLogo] = useState<number | null>(kit.logo_media_id)
  const fam = (k: string) => FONTS.find((f) => f.key === k)?.family ?? 'inherit'
  const save = () => void run(async () => {
    await api.saveBrandKit({ colors: c, heading_font: heading, body_font: body, ...(logo ? { logo_media_id: logo } : { clear_logo: true }) })
    onSaved()
  }, 'Brand kit saved')
  return (
    <>
      <PageHead eyebrow="Studio" title="Brand kit" />
      <p className="muted">New designs start from these colours, fonts and logo. Changing them never alters a design you already saved or a thumbnail that's approved.</p>
      {!kit.saved && <Notice>No kit saved yet. Designs use the default look until you save one.</Notice>}
      <Section title="Colours">
        <div className="list">
          {COLORS.map(([k, label, hint]) => (
            <div className="row" key={k}>
              <span className="row-main"><span className="row-title">{label}</span><span className="faint">{hint}</span></span>
              <input type="color" aria-label={label} value={c[k]} disabled={!edit} onChange={(e) => setC({ ...c, [k]: e.target.value })} style={{ width: '3rem', height: '2.2rem', padding: 0, border: 'none', background: 'none' }} />
            </div>
          ))}
        </div>
      </Section>
      <Section title="Fonts">
        <div className="stack">
          <Field label="Titles"><select className="select" value={heading} disabled={!edit} onChange={(e) => setHeading(e.target.value)}>{FONTS.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select></Field>
          <Field label="Smaller text"><select className="select" value={body} disabled={!edit} onChange={(e) => setBody(e.target.value)}>{FONTS.map((f) => <option key={f.key} value={f.key}>{f.label}</option>)}</select></Field>
        </div>
      </Section>
      <Section title="Logo">
        {images.length === 0 && <p className="muted">Upload a picture of your logo in Files and designs first, then choose it here.</p>}
        <div className="cluster" style={{ flexWrap: 'wrap' }}>
          {images.map((m) => (
            <button key={m.id} type="button" className="tile" disabled={!edit} aria-pressed={logo === m.id} onClick={() => setLogo(logo === m.id ? null : m.id)}
              style={{ width: '6rem', outline: logo === m.id ? '3px solid var(--brand)' : 'none' }}>
              <img src={`/api/library/${m.id}/file?inline=true`} alt={m.title} style={{ width: '100%', aspectRatio: '1', objectFit: 'contain', background: '#fff' }} />
            </button>
          ))}
        </div>
      </Section>
      <Section title="Preview">
        <div style={{ background: c.primary, borderRadius: 12, padding: '1.25rem', color: c.light, display: 'flex', gap: '1rem', alignItems: 'center' }}>
          {logo && <img src={`/api/library/${logo}/file?inline=true`} alt="" style={{ width: '4rem', height: '4rem', objectFit: 'contain' }} />}
          <div>
            <div style={{ fontFamily: fam(heading), fontSize: '1.7rem', fontWeight: 800, lineHeight: 1.1 }}>Walking in the Spirit</div>
            <div style={{ height: 4, width: 48, background: c.accent, margin: '.5rem 0' }} />
            <div style={{ fontFamily: fam(body), color: c.light }}>Bishop Curtis · Sunday 11 AM</div>
          </div>
        </div>
      </Section>
      {edit ? <div><button className="btn primary" disabled={busy} onClick={save}>Save brand kit</button></div> : <p className="muted">Only an owner or admin changes the brand kit.</p>}
    </>
  )
}
