import { useEffect, useRef, useState } from 'react'
import { api, can, type BrandKit, type DesignRow, type Media } from '../api'
import { type Doc, FONTS, loadFonts, render } from '../design/doc'
import { standIns } from '../design/standins'
import { useStore } from '../store'
import { Empty, HelpButton, Field, Notice, PageHead, Section, Skeleton, useDo, useLoad } from '../ui'
import { LibraryScreen } from './Library'
import { LogoPicker } from './LogoPicker'
import { WorkspaceCover } from './WorkspaceCover'

type Tab = 'files' | 'templates' | 'brand'

/** Studio: where graphics come from. Files and designs, and the brand kit every template starts from. */
export function StudioScreen() {
  const { me, open, clearOpen } = useStore()
  const [tab, setTab] = useState<Tab>(() => { try { return (localStorage.getItem('studio-tab') as Tab) || 'files' } catch { return 'files' } })
  useEffect(() => { if (open?.studio) { setTab(open.studio); clearOpen() } }, [open, clearOpen])
  useEffect(() => { try { localStorage.setItem('studio-tab', tab) } catch { /* optional */ } }, [tab])
  return (
    <>
      <PageHead eyebrow={me.org.name} title="Studio" />
      <div className="tabs-row">
        <div className="seg" role="group" aria-label="Studio">
          {([['files', 'Files'], ['templates', 'Templates'], ['brand', 'Brand kit']] as [Tab, string][]).map(([k, l]) => (
            <button key={k} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>
          ))}
        </div>
        <HelpButton topic={`studio.${tab}`} />
        <div className="toolbar" id="studio-acts" />
      </div>
      {tab === 'files' ? <LibraryScreen /> : tab === 'templates' ? <TemplatesPanel /> : <BrandKitPanel />}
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
  const designs = useLoad(() => api.designs())
  if (!kit.data) return <Skeleton rows={3} height={90} />
  return <KitForm key={kit.data.updated_at ?? 'new'} kit={kit.data} images={(lib.data ?? []).filter((m) => m.content_type.startsWith('image/') && !m.design_id)}
    designs={designs.data ?? []} edit={can(me, 'library.settings')} onSaved={kit.reload} />
}

function KitForm({ kit, images, designs, edit, onSaved }: { kit: BrandKit; images: Media[]; designs: DesignRow[]; edit: boolean; onSaved: () => void }) {
  const { busy, run } = useDo()
  const [c, setC] = useState(kit.colors)
  const [heading, setHeading] = useState(kit.heading_font)
  const [body, setBody] = useState(kit.body_font)
  const [logo, setLogo] = useState<number | null>(kit.logo_media_id)
  const [picking, setPicking] = useState(false)
  const { me } = useStore()
  const upload = can(me, 'library.write')
  const fam = (k: string) => FONTS.find((f) => f.key === k)?.family ?? 'inherit'
  const save = () => void run(async () => {
    await api.saveBrandKit({ colors: c, heading_font: heading, body_font: body, ...(logo ? { logo_media_id: logo } : { clear_logo: true }) })
    onSaved()
  }, 'Brand kit saved')
  return (
    <>
      <p className="lede">New designs start from these colours, fonts and logo. Changing them never alters a design you already saved or a thumbnail that's approved.</p>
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
        <div className="cluster" style={{ alignItems: 'center', gap: '1rem' }}>
          {logo
            ? <img src={`/api/library/${logo}/file?inline=true`} alt="Current logo" style={{ width: '5rem', height: '5rem', objectFit: 'contain', background: '#fff', borderRadius: 10, border: '1px solid var(--line, #0002)' }} />
            : <span className="muted">No logo chosen.</span>}
          {edit && <>
            <button type="button" className="btn" onClick={() => setPicking(true)}>{logo ? 'Change logo' : 'Choose logo'}</button>
            {logo && <button type="button" className="btn quiet" onClick={() => setLogo(null)}>Remove logo</button>}
          </>}
        </div>
        {picking && <LogoPicker images={images} current={logo} canUpload={upload} onClose={() => setPicking(false)} onUse={(m) => { setLogo(m.id); setPicking(false) }} />}
      </Section>
      <Section title="Preview">
        <div style={{ background: c.primary, borderRadius: 12, padding: '1.25rem', color: c.light, display: 'flex', gap: '1rem', alignItems: 'center' }}>
          {logo && <img src={`/api/library/${logo}/file?inline=true`} alt="" style={{ width: '4rem', height: '4rem', objectFit: 'contain' }} />}
          <div>
            <div style={{ fontFamily: fam(heading), fontSize: '1.7rem', fontWeight: 800, lineHeight: 1.1 }}>Walking in the Spirit</div>
            <div style={{ height: 4, width: 48, background: c.accent, margin: '.5rem 0' }} />
            <div style={{ fontFamily: fam(body), color: c.light }}>{standIns.speaker} · {standIns.when}</div>
          </div>
        </div>
      </Section>
      {edit ? <div><button className="btn primary" disabled={busy} onClick={save}>Save brand kit</button></div> : <p className="muted">Only an owner or admin changes the brand kit.</p>}
      {edit && <Section title="Default thumbnail"><WorkspaceCover media={images} designs={designs} canUpload={upload} /></Section>}
    </>
  )
}


function Thumb({ doc }: { doc: Doc }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let live = true
    const draw = () => {
      const c = ref.current
      if (!c || !live) return
      const k = 360 / Math.max(doc.w, doc.h)
      c.width = Math.round(doc.w * k); c.height = Math.round(doc.h * k)
      const ctx = c.getContext('2d')!
      ctx.setTransform(k, 0, 0, k, 0, 0)
      render(ctx, doc, new Map())
    }
    draw()
    void loadFonts(doc).then(draw)
    return () => { live = false }
  }, [doc])
  return <canvas ref={ref} style={{ width: '100%', aspectRatio: `${doc.w} / ${doc.h}`, borderRadius: 8, background: '#222' }} />
}

/** Saved looks. Made in the designer with "Save as template"; new designs can start from them. */
function TemplatesPanel() {
  const { me } = useStore()
  const list = useLoad(() => api.templates())
  const { busy, run } = useDo()
  const mayRemove = can(me, 'library.write')  // the server says no to someone else's template unless owner or admin
  return (
    <>
      <p className="lede">A template is a saved look. Open a design, choose "Save as template", and it appears when you start a new design. In the designer, mark which text is the title, speaker or date, and which picture is the photo or logo, so each service can fill them in.</p>
      {list.data === null ? <Skeleton rows={2} height={140} /> : list.data.length === 0 ? <Empty icon="brush" title="No templates yet">Make a design you like, then save it as a template.</Empty> : (
        <div className="tile-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(12rem, 1fr))', gap: '1rem' }}>
          {list.data.map((t) => (
            <div key={t.id} className="stack-s">
              <Thumb doc={t.doc} />
              <span className="row-title">{t.name}</span>
              <span className="faint">{t.width} × {t.height}</span>
              {mayRemove && <button className="btn sm quiet danger" disabled={busy} onClick={() => { if (window.confirm(`Remove the template "${t.name}"? Designs already made from it are not changed.`)) void run(async () => { await api.deleteTemplate(t.id); await list.reload() }, 'Template removed') }}>Remove</button>}
            </div>
          ))}
        </div>
      )}
    </>
  )
}
