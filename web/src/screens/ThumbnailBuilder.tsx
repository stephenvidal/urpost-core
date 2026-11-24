import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/instrument-sans'
import '@fontsource-variable/montserrat'
import '@fontsource-variable/oswald'
import '@fontsource-variable/playfair-display'
import '@fontsource/anton'
import '@fontsource/great-vibes'
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { api, type DesignRow, type Media } from '../api'
import { exportJpeg, loadFonts, render, type Images } from '../design/doc'
import { initialStyle, makeCoreDoc, styleFromDoc, type BuilderStyle } from '../design/coreBuilder'
import FrameSelector, { type CapturedFrame } from '../design/FrameSelector'
import './ThumbnailBuilder.css'

const Designer = lazy(() => import('./Designer'))
type Props = { title: string; seriesName?: string; mediaId: number | null; onClose: () => void; onAttach: (imageId: number) => Promise<void> }
type Source = { kind: 'frame'; frame: CapturedFrame; image: HTMLImageElement; url: string } | { kind: 'library'; id: number; image: HTMLImageElement }
type Saved = { signature: string; id: number; designId: number }
const imageFrom = (url: string) => new Promise<HTMLImageElement>((resolve, reject) => { const img = new Image(); img.onload = () => resolve(img); img.onerror = () => reject(new Error('That image could not be loaded. Choose another.')); img.src = url })

export default function ThumbnailBuilder({ title, seriesName, mediaId, onClose, onAttach }: Props) {
  const [copy, setCopy] = useState({ title, series: seriesName ?? '', subtitle: '', part: '' })
  const [style, setStyle] = useState<BuilderStyle>(initialStyle)
  const [source, setSource] = useState<Source | null>(null)
  const [media, setMedia] = useState<Media[] | null>(null), [designs, setDesigns] = useState<DesignRow[]>([])
  const [recording, setRecording] = useState<number | null>(mediaId)
  const [tab, setTab] = useState<'recording' | 'library'>('recording')
  const [message, setMessage] = useState(''), [busy, setBusy] = useState(false), [fontsReady, setFontsReady] = useState(false), [framePending, setFramePending] = useState(false)
  const busyRef = useRef(busy); busyRef.current = busy
  const [saved, setSaved] = useState<Saved | null>(null), [designer, setDesigner] = useState<number | null>(null)
  const [designerPreview, setDesignerPreview] = useState<{ signature: string; id: number } | null>(null)
  const canvas = useRef<HTMLCanvasElement>(null), dialog = useRef<HTMLDivElement>(null), key = useRef<{ signature: string; value: string } | null>(null), lastUrl = useRef(''), sourceVersion = useRef(0)
  useEffect(() => { let active = true; api.library().then(x => active && setMedia(x)).catch(() => active && setMessage('Library could not be loaded.')); api.designs().then(x => active && setDesigns(x)).catch(() => {}); return () => { active = false; sourceVersion.current++; if (lastUrl.current) URL.revokeObjectURL(lastUrl.current) } }, [])
  useEffect(() => { sourceVersion.current++; setFramePending(false) }, [recording, tab])
  useEffect(() => { void Promise.all([document.fonts.load('800 40px "Bricolage Grotesque Variable"'), document.fonts.load('700 40px "Instrument Sans Variable"'), document.fonts.load('600 40px "Instrument Sans Variable"')]).then(() => setFontsReady(true)) }, [])
  useEffect(() => {
    if (designer) return
    const previous = document.activeElement as HTMLElement | null
    const root = dialog.current
    root?.querySelector<HTMLElement>('button:not(:disabled)')?.focus()
    const trap = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busyRef.current) { e.preventDefault(); onClose(); return }
      if (e.key !== 'Tab' || !root) return
      const items = [...root.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), textarea:not(:disabled), select:not(:disabled), [tabindex]:not([tabindex="-1"])')].filter(el => el.offsetParent !== null && !el.closest('[inert]'))
      if (!items.length) { e.preventDefault(); return }
      const first = items[0], last = items[items.length - 1]
      if (e.shiftKey && (document.activeElement === first || !root.contains(document.activeElement))) { e.preventDefault(); last.focus() }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus() }
    }
    window.addEventListener('keydown', trap)
    return () => { window.removeEventListener('keydown', trap); previous?.focus() }
  }, [designer, onClose])
  const sourceKey = source?.kind === 'frame' ? source.url : source?.kind === 'library' ? String(source.id) : 'none'
  const signature = JSON.stringify([copy, style, sourceKey])
  const layout = useMemo(() => {
    if (!fontsReady) return { doc: null, error: '' }
    try { const ctx = document.createElement('canvas').getContext('2d')!; return { doc: makeCoreDoc(ctx, copy, style, source?.kind === 'frame' ? -1 : source?.id ?? null), error: '' } }
    catch (e) { return { doc: null, error: e instanceof Error ? e.message : 'Could not fit the text.' } }
  }, [copy, style, source, fontsReady])
  const images = useMemo<Images>(() => source ? new Map([[source.kind === 'frame' ? -1 : source.id, source.image]]) : new Map(), [source])
  useEffect(() => { let active = true; if (layout.doc && canvas.current) { void loadFonts(layout.doc).then(() => { if (active && canvas.current) render(canvas.current.getContext('2d')!, layout.doc!, images) }) } return () => { active = false } }, [layout.doc, images, designer])
  const selectFrame = async (frame: CapturedFrame) => {
    if (frame.suggested && source) return // Browsing tabs must not replace a deliberate choice.
    const request = ++sourceVersion.current, url = URL.createObjectURL(frame.blob)
    try { const image = await imageFrom(url); if (request !== sourceVersion.current) { URL.revokeObjectURL(url); return }; if (lastUrl.current) URL.revokeObjectURL(lastUrl.current); lastUrl.current = url; setSource({ kind: 'frame', frame, image, url }); setMessage('') }
    catch { URL.revokeObjectURL(url); if (request === sourceVersion.current) setMessage('Could not read that frame.') }
    finally { if (request === sourceVersion.current) setFramePending(false) }
  }
  const selectImage = async (id: number) => { const request = ++sourceVersion.current; setFramePending(true); try { const image = await imageFrom(`/api/library/${id}/file`); if (request !== sourceVersion.current) return; if (lastUrl.current) URL.revokeObjectURL(lastUrl.current); lastUrl.current = ''; setSource({ kind: 'library', id, image }); setMessage('') } catch (e) { if (request === sourceVersion.current) setMessage(e instanceof Error ? e.message : 'Could not read that image.') } finally { if (request === sourceVersion.current) setFramePending(false) } }
  const changeRecording = (id: number | null) => {
    sourceVersion.current++
    if (lastUrl.current) URL.revokeObjectURL(lastUrl.current)
    lastUrl.current = ''; setSource(null); setMessage(''); setRecording(id)
  }
  const chooseStyle = async (id: number) => { try { const d = await api.design(id); await loadFonts(d.doc); setStyle(current => styleFromDoc(d.doc, current)); setMessage('Style applied. Your title and picture are unchanged.') } catch (e) { setMessage(e instanceof Error ? e.message : 'Could not load that style.') } }
  const save = async (attach: boolean) => {
    if (!source || !layout.doc || !copy.title.trim() || busy || framePending) return
    setBusy(true); setMessage('')
    try {
      let result = saved?.signature === signature ? saved : null
      if (!result) {
        if (!key.current || key.current.signature !== signature) key.current = { signature, value: crypto.randomUUID() }
        const picture = await exportJpeg(layout.doc, images)
        const doc = source?.kind === 'frame' ? { ...layout.doc, bg: { ...layout.doc.bg, media_id: null }, builder: { frame_seconds: source.frame.at } } : layout.doc
        const d = await api.saveDesign({ name: copy.title.trim(), doc, picture, frame: source?.kind === 'frame' ? source.frame.blob : undefined, createKey: key.current.value })
        if (!d.media_id) throw new Error('The design was saved without an image. Open the Library to check it.')
        result = { signature, id: d.media_id, designId: d.id }; setSaved(result)
      }
      if (attach) { try { await onAttach(result.id); onClose() } catch (e) { setMessage(`Saved to the Library, but could not use it: ${e instanceof Error ? e.message : 'try again'}. Retry use without saving again.`) } }
      else setMessage('Saved to the Library. You can open it in Designer or use it here.')
    } catch (e) { setMessage(e instanceof Error ? e.message : 'Could not save. Try again.') }
    finally { setBusy(false) }
  }
  if (designer) return <Suspense fallback={<div className="tb-loading">Opening Designer…</div>}><Designer designId={designer} onClose={() => setDesigner(null)} onSaved={d => { if (d.media_id) { setSaved({ signature, id: d.media_id, designId: d.id }); setDesignerPreview({ signature, id: d.media_id }); setMessage('Showing your saved Designer edit. Changing a quick setting starts a new variation.') } }} /></Suspense>
  const videos = (media ?? []).filter(m => (m.content_type.startsWith('video/') || m.kind === 'recording') && !m.offloaded)
  const selectedMedia = media?.find(m => m.id === recording)
  const pictures = (media ?? []).filter(m => ['image/jpeg', 'image/png'].includes(m.content_type) && !m.offloaded)
  const activeSaved = saved?.signature === signature ? saved : null
  return <div className="tb" ref={dialog} role="dialog" aria-modal="true" aria-label="Build thumbnail" aria-busy={busy}>
    <header className="tb-head"><div><span className="tb-kicker">Core Build</span><h1>Build thumbnail</h1></div><button className="tb-close" type="button" onClick={onClose} disabled={busy} aria-label="Close thumbnail builder">×</button></header>
    <main className="tb-body" inert={busy}><section className="tb-preview"><div className="tb-preview-head"><div><span className="tb-kicker">Your preview</span><h2>Make the message visible.</h2></div><span>1280 × 720</span></div><canvas ref={canvas} width="1280" height="720" aria-label="Thumbnail preview" hidden={designerPreview?.signature === signature} />{designerPreview?.signature === signature && <img className="tb-rendered" src={`/api/library/${designerPreview.id}/file`} alt="Saved Designer thumbnail preview" />}<p className="tb-note">This is a preview. Nothing is added to the Library until you save.</p></section>
    <section className="tb-controls"><h2>Make it yours</h2><label className="tb-field"><span>Title</span><textarea aria-label="Title" value={copy.title} maxLength={250} onChange={e => setCopy({ ...copy, title: e.target.value })} /></label>
      <div className="tb-row"><label className="tb-field"><span>Subtitle <small>optional</small></span><input value={copy.subtitle} maxLength={160} onChange={e => setCopy({ ...copy, subtitle: e.target.value })} /></label><label className="tb-field"><span>Part <small>optional</small></span><input value={copy.part} maxLength={80} onChange={e => setCopy({ ...copy, part: e.target.value })} /></label></div>
      <label className="tb-field"><span>Series <small>optional</small></span><input value={copy.series} maxLength={120} onChange={e => setCopy({ ...copy, series: e.target.value })} /></label>
      <fieldset><legend>Title placement</legend><div className="tb-seg">{(['left', 'right'] as const).map(side => <button key={side} type="button" aria-pressed={style.side === side} onClick={() => setStyle({ ...style, side })}>{side === 'left' ? 'Left' : 'Right'}</button>)}</div></fieldset>
      <fieldset><legend>Picture</legend><div className="tb-seg"><button type="button" aria-pressed={tab === 'recording'} onClick={() => setTab('recording')}>Recording</button><button type="button" aria-pressed={tab === 'library'} onClick={() => setTab('library')}>Library images</button></div>
      {tab === 'recording' ? <>
        <label className="tb-field"><span>Recording</span><select value={recording ?? ''} onChange={e => changeRecording(e.target.value ? Number(e.target.value) : null)}><option value="">Choose a recording</option>{videos.map(m => <option key={m.id} value={m.id}>{m.title}</option>)}</select></label>
        {selectedMedia?.offloaded ? <p className="tb-note">This recording is offloaded. Restore it in Library or choose another recording or image.</p> : recording && videos.some(m => m.id === recording) ? <FrameSelector key={recording} id={recording} onPending={pending => { if (pending) sourceVersion.current++; setFramePending(pending) }} onFrame={f => void selectFrame(f)} /> : <p className="tb-note">{media === null ? 'Loading Library…' : recording ? 'This recording is unavailable. Choose another recording or a library image.' : 'Choose a recording to find a frame, or choose a library image.'}</p>}
      </> : pictures.length ? <div className="tb-pictures">{pictures.map(m => <button type="button" key={m.id} onClick={() => void selectImage(m.id)} aria-label={`Use ${m.title}`}><img src={`/api/library/${m.id}/file`} alt="" /><span>{m.title}</span></button>)}</div> : <p className="tb-note">{media === null ? 'Loading Library…' : 'No available JPEG or PNG images in the Library.'}</p>}
      {source && <><p className="tb-note">{source.kind === 'frame' ? `Frame selected · ${Math.floor(source.frame.at / 60)}:${String(Math.floor(source.frame.at % 60)).padStart(2, '0')}` : 'Library image selected'}</p><label className="tb-field"><span>Zoom</span><input type="range" min="1" max="3" step="0.01" value={style.zoom} onChange={e => setStyle({ ...style, zoom: Number(e.target.value) })} /></label><label className="tb-field"><span>Crop left to right</span><input type="range" min="0" max="1" step="0.01" value={style.fx} onChange={e => setStyle({ ...style, fx: Number(e.target.value) })} /></label><label className="tb-field"><span>Crop top to bottom</span><input type="range" min="0" max="1" step="0.01" value={style.fy} onChange={e => setStyle({ ...style, fy: Number(e.target.value) })} /></label></>}</fieldset>
      {designs.length > 0 && <label className="tb-field"><span>Reuse a saved style</span><select defaultValue="" onChange={e => { if (e.target.value) void chooseStyle(Number(e.target.value)); e.target.value = '' }}><option value="">Choose a design</option>{designs.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label>}
      <p className="tb-note">To use advanced editing, save first and open the design in Designer.</p>
    </section></main>
    <footer className="tb-footer">
      {layout.error && <p className="tb-error" role="alert">{layout.error}</p>}{message && <p className="tb-message" role="status">{message}</p>}
      <div className="tb-actions"><button type="button" disabled={busy || framePending || !source || !layout.doc || !copy.title.trim()} onClick={() => void save(true)}>{busy ? 'Saving…' : activeSaved ? 'Use saved image' : 'Save & use'}</button><button type="button" disabled={busy || framePending || !source || !layout.doc || !copy.title.trim() || !!activeSaved} onClick={() => void save(false)}>Save to library</button>{activeSaved && <button type="button" disabled={busy} onClick={() => setDesigner(activeSaved.designId)}>Open in Designer</button>}</div>
    </footer>
  </div>
}
