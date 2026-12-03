import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { api, can, type BrandKit, type DesignRow, type Media, type TemplateRow } from '../api'
import { type Doc, FONTS, loadFonts, render, SIZES } from '../design/doc'
import { SAMPLE_ID, sampleImages } from '../design/sample'
import { standIns } from '../design/standins'
import { useStore } from '../store'
import { dateShort, Empty, Field, Icon, Notice, PageHead, Section, Sheet, Skeleton, useDo, useLoad, useToast } from '../ui'
import { DesignSheet, Designer, LibraryScreen } from './Library'
import { LogoPicker } from './LogoPicker'
import { WorkspaceCover } from './WorkspaceCover'

type Tab = 'thumbnails' | 'templates' | 'files' | 'brand'
const TABS: [Tab, string][] = [['thumbnails', 'Thumbnails'], ['templates', 'Templates'], ['files', 'Files'], ['brand', 'Brand kit']]

/** Studio: where graphics come from. Thumbnails you made, the templates they start from, files, and the brand kit. */
export function StudioScreen() {
  const { me, open, clearOpen } = useStore()
  const [tab, setTab] = useState<Tab>(() => {
    try { const t = localStorage.getItem('studio-tab') as Tab; return TABS.some(([k]) => k === t) ? t : 'thumbnails' } catch { return 'thumbnails' }
  })
  useEffect(() => { if (open?.studio) { setTab(open.studio); clearOpen() } }, [open, clearOpen])
  useEffect(() => { try { localStorage.setItem('studio-tab', tab) } catch { /* optional */ } }, [tab])
  return (
    <>
      <PageHead eyebrow={me.org.name} title="Studio" help={`studio.${tab}`} />
      <div className="tabs-row">
        <div className="seg" role="group" aria-label="Studio">
          {TABS.map(([k, l]) => <button key={k} aria-pressed={tab === k} onClick={() => setTab(k)}>{l}</button>)}
        </div>
        <div className="toolbar" id="studio-acts" />
      </div>
      {tab === 'thumbnails' ? <ThumbnailsPanel onTemplates={() => setTab('templates')} /> : tab === 'templates' ? <TemplatesPanel /> : tab === 'files' ? <LibraryScreen /> : <BrandKitPanel />}
    </>
  )
}

/** The Studio toolbar beside the tabs (each panel puts its own buttons there). */
function useActs() {
  const [acts, setActs] = useState<HTMLElement | null>(null)
  useEffect(() => setActs(document.getElementById('studio-acts')), [])
  return acts
}

const sizeName = (w: number, h: number) => SIZES.find((s) => s.w === w && s.h === h)?.label ?? `${w} × ${h}`

type Opened = { designId?: number; template?: TemplateRow; open?: 'use' | 'edit'; newTemplate?: boolean; copyOf?: number; seriesId?: number | null } | null

function DesignerLayer({ opened, onClose, onChanged }: { opened: Opened; onClose: () => void; onChanged: () => void }) {
  if (!opened) return null
  return (
    <Suspense fallback={<div className="studio"><Skeleton rows={2} height={200} /></div>}>
      <Designer {...opened} onClose={() => { onClose(); onChanged() }} onSaved={onChanged} onTemplateSaved={onChanged} />
    </Suspense>
  )
}

// ---- Thumbnails: what was made and saved ---------------------------------------------------------------------
function ThumbnailsPanel({ onTemplates }: { onTemplates: () => void }) {
  const { me } = useStore()
  const designs = useLoad(() => api.designs())
  const templates = useLoad(() => api.templates())
  const [opened, setOpened] = useState<Opened>(null)
  const [sheet, setSheet] = useState<DesignRow | null>(null)
  const [size, setSize] = useState('all')
  const [group, setGroup] = useState<number | 'all' | 'none'>('all')
  const seriesList = useLoad(() => api.series().catch(() => []))
  const acts = useActs()
  const write = can(me, 'library.write')
  const names = useMemo(() => new Map((templates.data ?? []).map((t) => [t.id, t.name])), [templates.data])
  const schedules = useMemo(() => (seriesList.data ?? []).map((s) => ({ id: s.id, name: s.name })), [seriesList.data])
  const schedName = useMemo(() => new Map(schedules.map((s) => [s.id, s.name])), [schedules])
  const list = designs.data ?? []
  const sizes = [...new Set(list.map((d) => `${d.width}x${d.height}`))]
  const tagged = schedules.filter((s) => list.some((d) => d.series_id === s.id))
  const shown = list.filter((d) => (size === 'all' || `${d.width}x${d.height}` === size)
    && (group === 'all' || (group === 'none' ? !d.series_id : d.series_id === group)))
  const reload = () => { void designs.reload(); void templates.reload() }
  return (
    <>
      {write && acts && createPortal(<>
        <button className="btn sm primary" onClick={() => setOpened({})}><Icon name="brush" size={18} />New thumbnail</button>
      </>, acts)}
      <p className="lede">Thumbnails and title cards you made. Each one is its own picture: changing it never changes a template, and changing a template never changes it.</p>
      {sizes.length > 1 && (
        <div className="chip-row" role="group" aria-label="Size">
          <button className="chip" aria-pressed={size === 'all'} onClick={() => setSize('all')}>All {list.length}</button>
          {sizes.map((k) => { const [w, h] = k.split('x').map(Number); return <button key={k} className="chip" aria-pressed={size === k} onClick={() => setSize(k)}>{sizeName(w, h)} {list.filter((d) => d.width === w && d.height === h).length}</button> })}
        </div>
      )}
      {tagged.length > 0 && (
        <div className="chip-row" role="group" aria-label="Schedule">
          <button className="chip" aria-pressed={group === 'all'} onClick={() => setGroup('all')}>Every schedule</button>
          {tagged.map((s) => <button key={s.id} className="chip" aria-pressed={group === s.id} onClick={() => setGroup(s.id)}>{s.name} {list.filter((d) => d.series_id === s.id).length}</button>)}
          <button className="chip" aria-pressed={group === 'none'} onClick={() => setGroup('none')}>No schedule</button>
        </div>
      )}
      {designs.data === null ? <Skeleton rows={2} height={140} /> : list.length === 0 ? (
        <Empty icon="brush" title="No thumbnails yet" action={write ? <div className="cluster"><button className="btn primary" onClick={() => setOpened({})}>New thumbnail</button><button className="btn" onClick={onTemplates}>Start from a template</button></div> : undefined}>
          Make one from scratch or from one of your templates. Saved thumbnails show here.
        </Empty>
      ) : (
        <div className="thumb-grid">
          {shown.map((d) => (
            <button key={d.id} className="tile" onClick={() => setSheet(d)}>
              <span className="thumb wide">{d.media_id ? <img src={`/api/library/${d.media_id}/file?v=${d.version}`} alt="" loading="lazy" /> : <Icon name="brush" />}</span>
              <span className="meta">
                <span className="row-title clip">{d.name}</span>
                <span className="faint clip">{d.template_id && names.get(d.template_id) ? <>From “{names.get(d.template_id)}”</> : sizeName(d.width, d.height)} · {dateShort(d.updated_at, me.org.timezone)}</span>
                {(d.series_id || (d.tags ?? []).length > 0 || (d.used_on ?? []).length > 0) && (
                  <span className="tagline">
                    {d.series_id && schedName.get(d.series_id) ? <span className="s">{schedName.get(d.series_id)}</span> : null}
                    {(d.tags ?? []).slice(0, 3).map((t) => <span key={t}>{t}</span>)}
                    {(d.used_on ?? []).length > 0 && <span>Used {d.used_on!.length === 1 ? 'once' : `${d.used_on!.length} times`}</span>}
                  </span>
                )}
              </span>
            </button>
          ))}
        </div>
      )}
      {sheet && <DesignSheet d={sheet} template={sheet.template_id ? names.get(sheet.template_id) : undefined} series={schedules} onClose={() => setSheet(null)}
        onEdit={() => { setOpened({ designId: sheet.id }); setSheet(null) }} onDeleted={() => { setSheet(null); reload() }}
        onChanged={(d) => { setSheet(d); reload() }}
        onDuplicate={() => { setOpened({ copyOf: sheet.id, seriesId: sheet.series_id ?? null }); setSheet(null) }} />}
      <DesignerLayer opened={opened} onClose={() => setOpened(null)} onChanged={reload} />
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


/** A template drawn small, with the stand-in photo in an empty background or photo frame (previews only). */
function Thumb({ doc, big = false }: { doc: Doc; big?: boolean }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let live = true
    const images = sampleImages()
    const shown: Doc = { ...doc, layers: doc.layers.map((l) => (l.type === 'image' && l.slot === 'photo' && !l.media_id ? { ...l, media_id: SAMPLE_ID } : l)) }
    const pics = new Map(images)
    const draw = () => {
      const c = ref.current
      if (!c || !live) return
      const k = (big ? 900 : 420) / Math.max(doc.w, doc.h)
      c.width = Math.round(doc.w * k); c.height = Math.round(doc.h * k)
      const ctx = c.getContext('2d')!
      ctx.setTransform(k, 0, 0, k, 0, 0)
      render(ctx, shown, pics)
    }
    for (const id of [doc.bg.media_id, ...doc.layers.map((l) => (l.type === 'image' ? l.media_id : null))]) {
      if (!id || id <= 0 || pics.has(id)) continue
      const img = new Image(); img.onload = draw; img.src = `/api/library/${id}/file?inline=true`; pics.set(id, img)
    }
    draw()
    void import('../design/fonts').then(() => loadFonts(doc)).then(draw)
    for (const im of images.values()) if (!im.complete) im.addEventListener('load', draw, { once: true })
    return () => { live = false }
  }, [doc, big])
  return <canvas ref={ref} className="tpl-canvas" style={{ width: '100%', aspectRatio: `${doc.w} / ${doc.h}`, maxHeight: big ? '52vh' : undefined }} />
}

// ---- Templates: starting layouts, kept in one place -----------------------------------------------------------
function TemplatesPanel() {
  const { me } = useStore()
  const list = useLoad(() => api.templates())
  const alike = useLoad(() => api.templatesAlike().then((g) => (Array.isArray(g) ? g : [])).catch(() => [] as number[][]))
  const [opened, setOpened] = useState<Opened>(null)
  const [sheet, setSheet] = useState<TemplateRow | null>(null)
  const [tidy, setTidy] = useState<number[] | null>(null)
  const acts = useActs()
  const write = can(me, 'library.write')
  const rows = list.data ?? []
  const byId = new Map(rows.map((t) => [t.id, t]))
  const groups = (alike.data ?? []).map((g) => g.map((id) => byId.get(id)).filter((t): t is TemplateRow => !!t)).filter((g) => g.length > 1)
  const reload = async () => { await Promise.all([list.reload(), alike.reload()]) }
  return (
    <>
      {write && acts && createPortal(<button className="btn sm" onClick={() => setOpened({ newTemplate: true })}><Icon name="plus" size={18} />New template</button>, acts)}
      <p className="lede">Templates are starting layouts. Tap one and choose <strong>Use this template</strong> to make a thumbnail; the template stays as it is. <strong>Edit template</strong> changes the template itself.</p>
      {write && groups.map((g) => (
        <Notice key={g.map((t) => t.id).join('-')} tone="warn">
          <div className="spread" style={{ gap: '.75rem', flexWrap: 'wrap' }}>
            <span><strong>{g.length} templates look alike:</strong> {g.map((t) => `“${t.name}”`).join(', ')}. Keep one and remove the others?</span>
            <button className="btn sm" onClick={() => setTidy(g.map((t) => t.id))}>Tidy up</button>
          </div>
        </Notice>
      ))}
      {list.data === null ? <Skeleton rows={2} height={140} /> : rows.length === 0 ? (
        <Empty icon="brush" title="No templates yet" action={write ? <button className="btn primary" onClick={() => setOpened({ newTemplate: true })}>New template</button> : undefined}>
          Make a template once, then each week choose Use this template to make that service's thumbnail.
        </Empty>
      ) : (
        <div className="thumb-grid">
          {rows.map((t) => (
            <button key={t.id} className="tile tpl-tile" onClick={() => setSheet(t)}>
              <span className="thumb wide"><Thumb doc={t.doc} /></span>
              <span className="meta">
                <span className="row-title clip">{t.name}</span>
                <span className="faint clip">{t.used_by ? `Used ${t.used_by}×` : 'Not used yet'} · {sizeName(t.width, t.height)}</span>
              </span>
            </button>
          ))}
        </div>
      )}
      {sheet && <TemplateSheet t={sheet} others={rows.filter((x) => x.id !== sheet.id && x.width === sheet.width && x.height === sheet.height)} onClose={() => setSheet(null)}
        onUse={() => { setOpened({ template: sheet, open: 'use' }); setSheet(null) }}
        onEdit={() => { setOpened({ template: sheet, open: 'edit' }); setSheet(null) }}
        onMerge={() => { setTidy([sheet.id, ...rows.filter((x) => x.id !== sheet.id && x.width === sheet.width && x.height === sheet.height).map((x) => x.id)]); setSheet(null) }}
        onChanged={async (t) => { await reload(); setSheet(t) }} />}
      {tidy && <TidySheet templates={tidy.map((id) => byId.get(id)).filter((t): t is TemplateRow => !!t)} preselect={groups.find((g) => g.some((t) => t.id === tidy[0]))?.map((t) => t.id) ?? []}
        onClose={() => setTidy(null)} onDone={async () => { setTidy(null); await reload() }} />}
      <DesignerLayer opened={opened} onClose={() => setOpened(null)} onChanged={() => void reload()} />
    </>
  )
}

function TemplateSheet({ t, others, onClose, onUse, onEdit, onMerge, onChanged }: {
  t: TemplateRow; others: TemplateRow[]; onClose: () => void; onUse: () => void; onEdit: () => void; onMerge: () => void; onChanged: (t: TemplateRow | null) => Promise<void>
}) {
  const { me } = useStore()
  const { busy, run } = useDo()
  const toast = useToast()
  const [name, setName] = useState(t.name)
  const [confirm, setConfirm] = useState(false)
  const write = can(me, 'library.write')
  const mine = !!t.can_change
  return (
    <Sheet title={t.name} eyebrow="Template" onClose={onClose}>
      <Thumb doc={t.doc} big />
      <p className="muted" style={{ margin: 0 }}>{sizeName(t.width, t.height)} · {t.width} × {t.height}{t.used_by ? ` · ${t.used_by} thumbnail${t.used_by === 1 ? '' : 's'} made from it` : ''} · changed {dateShort(t.updated_at ?? t.created_at, me.org.timezone)}</p>
      {write && (
        <div className="stack-s">
          <button className="btn primary" onClick={onUse}><Icon name="brush" size={18} />Use this template</button>
          <span className="faint">Makes a new thumbnail from it. The template stays as it is.</span>
        </div>
      )}
      {mine && (
        <div className="stack-s">
          <button className="btn" onClick={onEdit}><Icon name="edit" size={18} />Edit template</button>
          <span className="faint">Changes the template itself. Thumbnails already made from it don't change.</span>
        </div>
      )}
      {mine && (
        <Section title="Name">
          <div className="cluster">
            <input className="input" style={{ flex: 1, minWidth: '12rem' }} value={name} aria-label="Template name" onChange={(e) => setName(e.target.value)} />
            <button className="btn" disabled={busy || !name.trim() || name.trim() === t.name} onClick={() => void run(async () => {
              const r = await api.updateTemplate(t.id, { version: t.version ?? 1, name: name.trim() }); await onChanged(r)
            }, 'Template renamed')}>Rename</button>
          </div>
        </Section>
      )}
      {mine && (
        <div className="cluster">
          {others.length > 0 && <button className="btn quiet" onClick={onMerge}>Merge with others…</button>}
          {confirm
            ? <><button className="btn danger" disabled={busy} onClick={() => void run(async () => {
                await api.deleteTemplate(t.id); await onChanged(null); onClose()
                toast(`“${t.name}” moved to Recently removed`, undefined, { label: 'Undo', run: async () => { await api.restoreFromBin('template', t.id); await onChanged(null) } })
              })}>Yes, remove</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
            : <button className="btn quiet danger" onClick={() => setConfirm(true)}><Icon name="trash" size={18} />Remove</button>}
        </div>
      )}
      {confirm && <p className="faint" style={{ margin: 0 }}>It goes to Recently removed for 30 days. Thumbnails made from it aren't changed.</p>}
    </Sheet>
  )
}

/** Keep one template and remove the others (to Recently removed). Thumbnails made from them aren't changed. */
function TidySheet({ templates, preselect, onClose, onDone }: { templates: TemplateRow[]; preselect: number[]; onClose: () => void; onDone: () => Promise<void> }) {
  const { me } = useStore()
  const toast = useToast()
  const { busy, run } = useDo()
  // keep the most used (then the newest) by default
  const first = [...templates].sort((a, b) => (b.used_by ?? 0) - (a.used_by ?? 0))[0]
  const [keep, setKeep] = useState(first?.id ?? 0)
  const [remove, setRemove] = useState<Set<number>>(() => new Set((preselect.length ? preselect : templates.map((t) => t.id)).filter((id) => id !== first?.id)))
  const toggle = (id: number) => setRemove((r) => { const n = new Set(r); if (n.has(id)) n.delete(id); else n.add(id); return n })
  const kept = templates.find((t) => t.id === keep)
  const gone = templates.filter((t) => t.id !== keep && remove.has(t.id))
  const blocked = gone.filter((t) => !t.can_change)
  return (
    <Sheet title="Tidy up templates" eyebrow="Templates" onClose={onClose}>
      <p className="muted" style={{ margin: 0 }}>Choose the one to keep, then tick the ones to remove. Removed templates go to Recently removed for 30 days, and thumbnails made from them count as made from the one you keep. No thumbnail changes.</p>
      <div className="tidy-grid">
        {[...templates].sort((a, b) => Number(b.id === first?.id) - Number(a.id === first?.id)).map((t) => {
          const isKeep = t.id === keep
          return (
            <div key={t.id} className={`tidy-card ${isKeep ? 'keep' : remove.has(t.id) ? 'gone' : ''}`}>
              <Thumb doc={t.doc} />
              <span className="row-title clip">{t.name}</span>
              <span className="faint">{t.used_by ? `Used ${t.used_by}×` : 'Not used yet'} · {dateShort(t.updated_at ?? t.created_at, me.org.timezone)}</span>
              <div className="cluster">
                <button className="btn sm" aria-pressed={isKeep} onClick={() => { setKeep(t.id); setRemove((r) => { const n = new Set(r); n.delete(t.id); return n }) }}>{isKeep ? '✓ Keeping this' : 'Keep this one'}</button>
                {!isKeep && <label className="check"><input type="checkbox" checked={remove.has(t.id)} onChange={() => toggle(t.id)} /> Remove</label>}
              </div>
            </div>
          )
        })}
      </div>
      {blocked.length > 0 && <Notice tone="warn">Only the person who made it, an owner or an admin can remove {blocked.map((t) => `“${t.name}”`).join(', ')}.</Notice>}
      <div className="cluster">
        <button className="btn primary" disabled={busy || !kept || gone.length === 0 || blocked.length > 0} onClick={() => void run(async () => {
          await api.mergeTemplates(keep, gone.map((t) => t.id))
          await onDone()
          toast(`Kept “${kept!.name}”, removed ${gone.length}`, undefined, { label: 'Undo', run: async () => { for (const t of gone) await api.restoreFromBin('template', t.id); await onDone() } })
        })}>{gone.length ? `Keep “${kept?.name}” and remove ${gone.length}` : 'Tick at least one to remove'}</button>
        <button className="btn quiet" onClick={onClose}>Cancel</button>
      </div>
    </Sheet>
  )
}
