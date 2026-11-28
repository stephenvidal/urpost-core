import { useEffect, useMemo, useRef, useState } from 'react'
import type { ThemeCtl } from '../App'
import { api, can } from '../api'
import { useStore } from '../store'
import { BODY_FONTS, DEFAULT_ORG, DISPLAY_FONTS, LIVE_RED, SEASONS, TEXT_SIZES, bodyCss, brandFor, displaySpec, nearLive, nearestSafe, seasonToday, type BodyFont, type ColourId, type DisplayFont, type GoogleFont, type Mode, type Motion, type OrgLook, type SeasonId, type TextSize } from '../theme'
import { Field, Icon, Notice, PageHead, Section, Sheet, Skeleton, useDo, useLoad } from '../ui'
import { LogoPicker } from './LogoPicker'

const MODES: { id: Mode; label: string }[] = [{ id: 'auto', label: 'Match device' }, { id: 'light', label: 'Light' }, { id: 'dark', label: 'Dark' }]
const MOTIONS: { id: Motion; label: string }[] = [{ id: 'auto', label: 'Match device' }, { id: 'reduce', label: 'Reduce' }, { id: 'full', label: 'Full' }]
const SAMPLE = 'Walking in the Spirit'
const HEXRE = /^#[0-9a-fA-F]{6}$/

export function AppearanceScreen({ theme }: { theme: ThemeCtl }) {
  const { me } = useStore()
  const { look, setPrefs } = theme
  return (
    <>
      <PageHead eyebrow="Settings" title="Appearance" lede="Your own look is saved to your account. The church's colour, fonts and name are set once for everyone." />
      <Section title="Your look">
        <div className="card pad stack">
          <Field label="Light or dark">
            <div><div className="seg" role="group" aria-label="Light or dark">
              {MODES.map((m) => <button key={m.id} aria-pressed={look.prefs.mode === m.id} onClick={() => setPrefs({ mode: m.id })}>{m.label}</button>)}
            </div></div>
          </Field>
          <Field label="Text size">
            <div><div className="seg" role="group" aria-label="Text size">
              {TEXT_SIZES.map((n) => <button key={n} className="num" aria-pressed={look.prefs.text_size === n} onClick={() => setPrefs({ text_size: n as TextSize })}>{n}%</button>)}
            </div></div>
          </Field>
          <Field label="Motion">
            <div><div className="seg" role="group" aria-label="Motion">
              {MOTIONS.map((m) => <button key={m.id} aria-pressed={look.prefs.motion === m.id} onClick={() => setPrefs({ motion: m.id })}>{m.label}</button>)}
            </div></div>
          </Field>
          <p className="faint">Only you see these. Everyone else keeps their own.</p>
        </div>
      </Section>
      {can(me, 'library.settings')
        ? <ChurchLook theme={theme} />
        : <Section title="The church's look"><p className="muted">{(me.org.appearance ?? DEFAULT_ORG).app_name || me.org.name} uses {describe(me.org.appearance ?? DEFAULT_ORG, me.org.timezone)}. An owner or admin can change it.</p></Section>}
    </>
  )
}

const fontName = (id: string, google?: Record<string, GoogleFont>) => (id in DISPLAY_FONTS ? DISPLAY_FONTS[id as DisplayFont].name : id in BODY_FONTS ? BODY_FONTS[id as BodyFont].name : google?.[id.slice(2)]?.family ?? id.slice(2))

function describe(o: OrgLook, tz: string): string {
  const colour = o.colour === 'year' ? `${SEASONS[seasonToday(tz)].name} (it follows the church year)` : o.colour === 'custom' ? `its own colour ${o.custom}` : SEASONS[o.colour as SeasonId].name
  return `${colour}, with ${fontName(o.display_font, o.google)} titles and ${fontName(o.body_font, o.google)} text`
}

function ChurchLook({ theme }: { theme: ThemeCtl }) {
  const { me, reloadMe } = useStore()
  const saved = me.org.appearance ?? DEFAULT_ORG
  const tz = me.org.timezone
  const [draft, setDraft] = useState<OrgLook>(saved)
  const [picking, setPicking] = useState(false)
  const [hex, setHex] = useState(saved.custom)
  const { busy, run } = useDo()
  const lib = useLoad(() => api.library())
  const images = useMemo(() => (lib.data ?? []).filter((m) => m.content_type.startsWith('image/') && !m.design_id), [lib.data])
  const dirty = JSON.stringify({ ...draft, saved: 0 }) !== JSON.stringify({ ...saved, saved: 0 })
  // Everything is shown on the whole app while it's being chosen, and put back if the person leaves without saving.
  const { setPreview } = theme
  useEffect(() => { setPreview(dirty ? draft : null) }, [draft, dirty, setPreview])
  useEffect(() => () => setPreview(null), [setPreview])
  const set = (p: Partial<OrgLook>) => setDraft((d) => ({ ...d, ...p }))
  const pickHex = (v: string) => { setHex(v); if (HEXRE.test(v)) set({ colour: 'custom', custom: v.toUpperCase() }) }
  const close = draft.colour === 'custom' && nearLive(draft.custom)
  const save = () => run(async () => { await api.saveAppearance({ colour: draft.colour, custom: draft.custom, display_font: draft.display_font, body_font: draft.body_font, app_name: draft.app_name, ...(draft.logo_media_id ? { logo_media_id: draft.logo_media_id } : { clear_logo: true }) }); await reloadMe() }, 'The church look is saved. Everyone gets it on their next load.')
  const reset = () => { if (!window.confirm('Go back to the urPost look? Colour follows the church year, with Bodoni Moda and Hanken Grotesk, and the name and logo are cleared.')) return; void run(async () => { await api.saveAppearance({ reset: true }); await reloadMe(); setDraft(DEFAULT_ORG); setHex(DEFAULT_ORG.custom) }, 'Back to the urPost look') }
  const season = seasonToday(tz)
  const swatch = (id: ColourId) => { const b = brandFor({ ...draft, colour: id }, tz); return b.light }
  return (
    <Section title="The church's look">
      <div className="card pad stack">
        <Field label="Brand colour">
          <div className="colour-grid" role="group" aria-label="Brand colour">
            <button className="colour-card" aria-pressed={draft.colour === 'year'} onClick={() => set({ colour: 'year' })}>
              <i style={{ background: SEASONS[season].light }} aria-hidden="true" /><span className="row-title">Follow the church year</span><span className="faint">Today: {SEASONS[season].name}</span>
            </button>
            {(Object.keys(SEASONS) as SeasonId[]).map((id) => (
              <button key={id} className="colour-card" aria-pressed={draft.colour === id} onClick={() => set({ colour: id })}>
                <i style={{ background: swatch(id) }} aria-hidden="true" /><span className="row-title">{SEASONS[id].name}</span><span className="faint">{SEASONS[id].when}</span>
              </button>
            ))}
            <div className="colour-card custom" aria-pressed={draft.colour === 'custom'} onClick={() => set({ colour: 'custom' })} role="group" aria-label="Custom colour">
              <input type="color" aria-label="Pick a custom colour" value={draft.custom.toLowerCase()} onChange={(e) => { setHex(e.target.value.toUpperCase()); set({ colour: 'custom', custom: e.target.value.toUpperCase() }) }} />
              <span className="row-title">Custom</span>
              <input className="input hex num" aria-label="Custom colour as hex" value={hex} maxLength={7} onChange={(e) => pickHex(e.target.value)} onFocus={() => set({ colour: 'custom' })} />
            </div>
          </div>
        </Field>
        {draft.colour === 'custom' && !HEXRE.test(hex) && <p className="faint">A colour looks like #4B44C2.</p>}
        {close && (
          <Notice tone="warn"><b>This is close to the live colour.</b> People may read it as "on air".{' '}
            <button className="btn sm" onClick={() => { const s = nearestSafe(draft.custom).toUpperCase(); setHex(s); set({ custom: s }) }}>Use {nearestSafe(draft.custom).toUpperCase()} instead</button>
            <span className="faint"> Live red is {LIVE_RED}. You can still save this one.</span></Notice>
        )}
        <div className="two-up">
          <FontPicker kind="display" label="Titles" value={draft.display_font} google={draft.google} onPick={(v, g) => set({ display_font: v, google: { ...draft.google, ...(g ? { [v.slice(2)]: g } : {}) } })} />
          <FontPicker kind="body" label="Everything else" value={draft.body_font} google={draft.google} onPick={(v, g) => set({ body_font: v, google: { ...draft.google, ...(g ? { [v.slice(2)]: g } : {}) } })} />
        </div>
        <div className="two-up">
          <Field label="App name"><input className="input" value={draft.app_name} maxLength={40} placeholder="urPost" onChange={(e) => set({ app_name: e.target.value })} /></Field>
          <Field label="Logo">
            <div className="cluster" style={{ alignItems: 'center', gap: 10 }}>
              {draft.logo_media_id ? <img src={`/api/library/${draft.logo_media_id}/file?inline=true`} alt="Current logo" className="logo-chip" /> : <span className="faint">The urPost mark</span>}
              <button type="button" className="btn sm" onClick={() => setPicking(true)}>{draft.logo_media_id ? 'Change logo' : 'Choose logo'}</button>
              {draft.logo_media_id && <button type="button" className="btn sm quiet" onClick={() => set({ logo_media_id: null })}>Remove</button>}
            </div>
          </Field>
        </div>
        {picking && <LogoPicker images={images} current={draft.logo_media_id} canUpload={can(me, 'library.write')} onClose={() => setPicking(false)} onUse={(m) => { set({ logo_media_id: m.id }); setPicking(false) }} />}
        <div className="look-preview" aria-label="Preview">
          <p className="look-state"><i className="tally" aria-hidden="true" />Sunday is nearly ready.</p>
          <h3 className="svc-title">{SAMPLE}</h3>
          <p className="look-sentence">10:00 AM, Sunday service, public. Words, thumbnail and channels are set.</p>
          <div className="cluster"><button className="btn primary" tabIndex={-1}>Schedule service</button><button className="btn" tabIndex={-1}>See pre-flight</button></div>
        </div>
        <p className="faint">The whole app shows this look while you choose. Nothing changes for anyone else until you save. Colours for live, done and "look at this" never change.</p>
        <div className="cluster" style={{ gap: 10 }}>
          <button className="btn primary" disabled={busy || !dirty || (draft.colour === 'custom' && !HEXRE.test(hex))} onClick={() => void save()}><Icon name="check" size={18} />Save for everyone</button>
          <button className="btn" disabled={busy || !dirty} onClick={() => { setDraft(saved); setHex(saved.custom) }}>Undo changes</button>
          <button className="btn quiet" disabled={busy || (!saved.saved && !dirty)} onClick={reset}>Back to urPost defaults</button>
        </div>
      </div>
    </Section>
  )
}

const CATS: [string, string][] = [['', 'All'], ['serif', 'Serif'], ['sans-serif', 'Sans'], ['display', 'Display'], ['handwriting', 'Handwriting'], ['monospace', 'Mono']]
const CAT_NAME: Record<string, string> = { serif: 'Serif', 'sans-serif': 'Sans', display: 'Display', handwriting: 'Handwriting', monospace: 'Mono' }

/** Chooses a font: the few bundled with urPost, a short suggested list, then every Google font by search. A Google font is
 *  downloaded to this server when picked (so nobody's browser calls Google) and the ones not chosen are deleted on save. */
function FontPicker({ kind, label, value, google, onPick }: { kind: 'display' | 'body'; label: string; value: string; google?: Record<string, GoogleFont>; onPick: (value: string, g?: GoogleFont) => void }) {
  const [open, setOpen] = useState(false)
  const css = kind === 'display' ? displaySpec(value, google).css : bodyCss(value, google)
  return (
    <Field label={label}>
      <button type="button" className="font-current" onClick={() => setOpen(true)} aria-label={`${label} font: ${fontName(value, google)}. Change`}>
        <span style={{ fontFamily: css, fontStyle: kind === 'display' && displaySpec(value, google).italic ? 'italic' : 'normal' }}>{fontName(value, google)}</span>
        <span className="faint">Change</span>
      </button>
      {open && <FontSheet kind={kind} label={label} value={value} onClose={() => setOpen(false)} onPick={(v, g) => { onPick(v, g); setOpen(false) }} />}
    </Field>
  )
}

function FontSheet({ kind, label, value, onClose, onPick }: { kind: 'display' | 'body'; label: string; value: string; onClose: () => void; onPick: (value: string, g?: GoogleFont) => void }) {
  const [q, setQ] = useState('')
  const [cat, setCat] = useState('')
  const [rows, setRows] = useState<{ id: string; family: string; category: string }[]>([])
  const [total, setTotal] = useState(0)
  const [suggested, setSuggested] = useState<{ id: string; family: string; category: string }[]>([])
  const [loading, setLoading] = useState(true)
  const [getting, setGetting] = useState<string | null>(null)
  const [error, setError] = useState('')
  const timer = useRef<number>(0)
  const bundled = Object.entries(kind === 'display' ? DISPLAY_FONTS : BODY_FONTS).map(([id, f]) => ({ id, family: f.name }))
  const load = (offset: number) => {
    setLoading(true)
    void api.googleFonts(kind, q, cat, offset).then((r) => { setRows((cur) => (offset ? [...cur, ...r.fonts] : r.fonts)); setTotal(r.total); setSuggested(r.suggested) }).catch((e) => setError(e instanceof Error ? e.message : String(e))).finally(() => setLoading(false))
  }
  useEffect(() => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => load(0), q ? 250 : 0); return () => window.clearTimeout(timer.current) }, [q, cat])  // eslint-disable-line react-hooks/exhaustive-deps
  const take = async (id: string, family: string) => {
    setGetting(id); setError('')
    try { onPick(`g:${id}`, await api.getGoogleFont(id, kind)) } catch (e) { setError(e instanceof Error ? e.message : `Couldn't get ${family}.`); setGetting(null) }
  }
  const Row = ({ id, family, category, on, act }: { id: string; family: string; category?: string; on: boolean; act: () => void }) => (
    <button type="button" className="font-row" aria-pressed={on} disabled={!!getting} onClick={act}>
      <span className="row-title">{family}</span>
      <span className="faint">{getting === id ? 'Getting it…' : on ? 'In use' : category ? CAT_NAME[category] ?? category : 'Bundled'}</span>
    </button>
  )
  const browsing = !q && !cat
  return (
    <Sheet title={`${label} font`} eyebrow="Appearance" onClose={onClose}>
      <div className="stack">
        <input className="input" type="search" placeholder="Search all Google Fonts" aria-label="Search fonts" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="cluster" role="group" aria-label="Kind of font">
          {CATS.map(([k, n]) => <button key={k} type="button" className="chip-btn" aria-pressed={cat === k} onClick={() => setCat(k)}>{n}</button>)}
        </div>
        {error && <Notice tone="bad">{error}</Notice>}
        {browsing && <>
          <h3 className="font-h">Bundled with urPost</h3>
          <div className="font-list">{bundled.map((f) => <Row key={f.id} id={f.id} family={f.family} on={value === f.id} act={() => onPick(f.id)} />)}</div>
          <h3 className="font-h">Suggested</h3>
          <div className="font-list">{suggested.filter((f) => !bundled.some((b) => b.id === f.id)).map((f) => <Row key={f.id} {...f} on={value === `g:${f.id}`} act={() => void take(f.id, f.family)} />)}</div>
        </>}
        <h3 className="font-h">{browsing ? 'All Google Fonts' : `${total} found`}</h3>
        {loading && !rows.length ? <Skeleton rows={4} /> : (
          <div className="font-list">{rows.map((f) => <Row key={f.id} {...f} on={value === `g:${f.id}`} act={() => void take(f.id, f.family)} />)}</div>
        )}
        {rows.length < total && <button type="button" className="btn" disabled={loading} onClick={() => load(rows.length)}>Show more</button>}
        {!loading && !rows.length && <p className="muted">No font matches that.</p>}
        <p className="faint">A Google font is downloaded to this server once, when you pick it, so nobody's browser asks Google for it. Fonts you don't keep are deleted when you save.</p>
      </div>
    </Sheet>
  )
}
