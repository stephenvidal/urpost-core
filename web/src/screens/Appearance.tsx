import { useEffect, useMemo, useState } from 'react'
import type { ThemeCtl } from '../App'
import { api, can } from '../api'
import { useStore } from '../store'
import { BODY_FONTS, DEFAULT_ORG, DISPLAY_FONTS, LIVE_RED, SEASONS, TEXT_SIZES, brandFor, nearLive, nearestSafe, seasonToday, type BodyFont, type ColourId, type DisplayFont, type Mode, type Motion, type OrgLook, type SeasonId, type TextSize } from '../theme'
import { Field, Icon, Notice, PageHead, Section, useDo, useLoad } from '../ui'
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

function describe(o: OrgLook, tz: string): string {
  const colour = o.colour === 'year' ? `${SEASONS[seasonToday(tz)].name} (it follows the church year)` : o.colour === 'custom' ? `its own colour ${o.custom}` : SEASONS[o.colour as SeasonId].name
  return `${colour}, with ${DISPLAY_FONTS[o.display_font].name} titles and ${BODY_FONTS[o.body_font].name} text`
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
          <Field label="Titles">
            <select className="select" value={draft.display_font} onChange={(e) => set({ display_font: e.target.value as DisplayFont })}>
              {(Object.keys(DISPLAY_FONTS) as DisplayFont[]).map((k) => <option key={k} value={k}>{DISPLAY_FONTS[k].name}</option>)}
            </select>
          </Field>
          <Field label="Everything else">
            <select className="select" value={draft.body_font} onChange={(e) => set({ body_font: e.target.value as BodyFont })}>
              {(Object.keys(BODY_FONTS) as BodyFont[]).map((k) => <option key={k} value={k}>{BODY_FONTS[k].name}</option>)}
            </select>
          </Field>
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
