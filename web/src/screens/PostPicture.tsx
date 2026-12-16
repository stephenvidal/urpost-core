import DesignStudio, { compose, type Concept } from './DesignStudio'
import '../design/fonts'
import { blankPicturePrompt, canGenerate, PicturePrompt, pictureRequest } from './PicturePrompt'
import './PostPreview.css'
import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { aiOf, api, can, type BrandKit, type Content, type Media, type PictureView } from '../api'
import { useStore } from '../store'
import { Icon, Notice, Skeleton, useDo, useToast } from '../ui'
import { candidate } from '../design/autodesign'
import { exportJpeg, loadFonts, render, type Doc, type Images } from '../design/doc'
import { capture, seek } from '../design/FrameSelector'
import { ARTISTIC, TEMPLATES, type Template } from '../design/templates'
import { Designer } from './Library'

/** Where the picture behind the words comes from. */
type Source = 'quote' | 'frame' | 'ai' | 'library'
const SOURCES: { key: Source; label: string; hint: string }[] = [
  { key: 'quote', label: 'Quote card', hint: 'The words on the church colours' },
  { key: 'frame', label: 'Speaker frame', hint: 'A still from the recording at that moment' },
  { key: 'ai', label: 'AI picture', hint: 'Describe the image separately from the words on your post' },
  { key: 'library', label: 'From the library', hint: 'A picture you already have' },
]
/** The layouts each source walks through, boldest first; "Three more" moves along. Words fill the title slot. */
const LOOKS: Record<Source, string[]> = {
  quote: ['quote', 'bigword', 'script', 'verse', 'sunrise', 'echo', 'blocks', 'centered', 'series'],
  frame: ['quote', 'poster', 'halo', 'editorial', 'centered', 'hero', 'split', 'bigword', 'blocks'],
  ai: ['quote', 'poster', 'centered', 'bigword', 'echo', 'editorial', 'lower', 'hero', 'blocks'],
  library: ['quote', 'poster', 'centered', 'bigword', 'echo', 'editorial', 'hero', 'halo', 'blocks'],
}
const ALL: Template[] = [...TEMPLATES, ...ARTISTIC]
const SHAPES = { square: { w: 1080, h: 1080, label: 'Square', gen: 'square' }, portrait: { w: 1080, h: 1350, label: 'Portrait 4:5', gen: 'portrait' } } as const
type Shape = keyof typeof SHAPES
const FRAME = -1 // a frame grabbed in the browser; the server stores it when the design is saved

/** The line a picture shows: the quote the AI found, else the post's first sentence, kept short enough for a picture. */
export function pictureWords(c: Content): string {
  const ai = aiOf(c.revisions[0])
  if (ai?.quote) return ai.quote
  const text = c.revisions[c.revisions.length - 1].body.replace(/#[\p{L}\p{N}_]+/gu, '').trim()
  const first = (text.split(/(?<=[.!?])\s+|\n+/)[0] ?? '').trim()
  const words = first.split(/\s+/).filter(Boolean)
  return words.length > 24 ? `${words.slice(0, 24).join(' ')}…` : first
}

const imageFrom = (src: string) => new Promise<HTMLImageElement>((ok, bad) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => bad(new Error('That picture could not be loaded')); i.src = src })

/** A still from a recording at a moment, grabbed in the browser (it never leaves it until the picture is saved). */
async function grab(mediaId: number, at: number): Promise<{ blob: Blob; at: number }> {
  const v = document.createElement('video')
  v.muted = true; v.playsInline = true; v.preload = 'auto'
  v.src = `/api/library/${mediaId}/file`
  await new Promise<void>((ok, bad) => {
    const t = window.setTimeout(() => bad(new Error('The recording took too long to open')), 15000)
    v.addEventListener('loadedmetadata', () => { clearTimeout(t); ok() }, { once: true })
    v.addEventListener('error', () => { clearTimeout(t); bad(new Error('This browser could not play the recording, so no frame can be taken from it')) }, { once: true })
  })
  for (const step of [0, 3, 6, 10]) {  // a dark frame (a fade, a cut) is skipped for one a moment later
    const when = Math.max(0, Math.min((v.duration || at + 1) - 0.1, at + step))
    await seek(v, when)
    const blob = await capture(v)
    if (blob) { v.removeAttribute('src'); v.load(); return { blob, at: when } }
  }
  throw new Error('Every frame near that moment is too dark. Try another moment')
}

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

/** A post's picture: a quote card, a speaker frame, an AI picture or a library picture, laid out in the brand kit.
 *  Choosing one saves it as a design (so it can be opened in the designer) and makes a new revision of the post with
 *  it, which an Admin approves like any other change. */
export function PostPicture({ c }: { c: Content }) {
  const { me, refresh } = useStore()
  const toast = useToast()
  const last = c.revisions[c.revisions.length - 1]
  const ai = aiOf(c.revisions[0])
  const current = last.media_id ?? c.media_id
  const [currentMedia, setCurrentMedia] = useState<Media | null>(null)
  const [open, setOpen] = useState(false)
  const may = can(me, 'content.write') && can(me, 'library.write')
  useEffect(() => {
    let live = true
    if (!current) { setCurrentMedia(null); return }
    api.media(current).then((m) => { if (live) setCurrentMedia(m) }).catch(() => undefined)
    return () => { live = false }
  }, [current])
  const isVideo = !!currentMedia && (currentMedia.content_type.startsWith('video/') || currentMedia.kind === 'clip' || currentMedia.kind === 'recording')
  if (isVideo || ai?.part === 'clip' || ai?.part === 'video' || ai?.part === 'article') return null  // a video post carries its video
  const quotePost = ai?.part === 'quote'
  return (
    <div className="pp stack-s" data-testid="post-picture">
      <div className="spread"><span className="eyebrow" style={{ margin: 0 }}><Icon name="image" size={14} /> Picture</span>
        {current && currentMedia && <span className="faint clip">{currentMedia.title}</span>}</div>
      {current ? <img className="pp-now" src={`/api/library/${current}/file`} alt={currentMedia?.alt ?? 'The post’s picture'} /> : !open && (
        <p className="faint">{quotePost ? 'A quote post needs its picture. Make one from the quote below.' : 'No picture yet. Posts with a picture do better, and Instagram needs one.'}</p>
      )}
      {may && !open && (
        <div className="cluster">
          <button className={`btn sm ${current ? '' : 'primary'}`} onClick={() => setOpen(true)}><Icon name="spark" size={16} />{current ? 'Make a different picture' : 'Make a picture'}</button>
          {current && <RemovePicture c={c} onDone={() => toast(`Picture removed in revision ${last.rev + 1}`)} />}
        </div>
      )}
      {open && <Maker c={c} onClose={() => setOpen(false)} onUsed={async (rev) => { await refresh(); setOpen(false); toast(`Picture set in revision ${rev}, ready to approve`) }} />}
    </div>
  )
}

function RemovePicture({ c, onDone }: { c: Content; onDone: () => void }) {
  const { refresh } = useStore()
  const { busy, run } = useDo()
  const last = c.revisions[c.revisions.length - 1]
  if (!last.media_id) return null
  return <button className="btn sm quiet" disabled={busy} onClick={async () => { if (await run(() => api.edit(c.id, last.body, { media_id: null }))) { await refresh(); onDone() } }}>Remove</button>
}

function Maker({ c, onClose, onUsed }: { c: Content; onClose: () => void; onUsed: (rev: number) => Promise<void> }) {
  const { me } = useStore()
  const last = c.revisions[c.revisions.length - 1]
  const ai = aiOf(c.revisions[0])
  const recording = ai?.recording_id ?? null
  const [words, setWords] = useState(() => pictureWords(c))
  const [byline, setByline] = useState(me.org.church?.speaker ?? '')
  const [source, setSource] = useState<Source>('quote')
  const [shape, setShape] = useState<Shape>('square')
  const [page, setPage] = useState(0)
  const [concept, setConcept] = useState<Concept | null>(null)
  const [pick, setPick] = useState(0)
  const [kit, setKit] = useState<BrandKit | null>(null)
  const [pictures, setPictures] = useState<PictureView | null>(null)
  const [library, setLibrary] = useState<Media[] | null>(null)
  const [frame, setFrame] = useState<{ blob: Blob; at: number; img: HTMLImageElement } | null>(null)
  const [frameAt, setFrameAt] = useState<number>(Math.max(0, (ai?.start ?? 0) + 1))
  const [prompt, setPrompt] = useState(blankPicturePrompt)
  const [generated, setGenerated] = useState<{ id: number; img: HTMLImageElement } | null>(null)
  const [bg, setBg] = useState<{ id: number; img: HTMLImageElement } | null>(null)
  const [logo, setLogo] = useState<HTMLImageElement | null>(null)
  const [status, setStatus] = useState('')
  const [designer, setDesigner] = useState<number | null>(null)
  const { busy, run } = useDo()
  const key = useRef<{ sig: string; value: string } | null>(null)

  useEffect(() => { api.brandKit().then((k) => setKit(k.saved ? k : null)).catch(() => undefined); api.pictures().then(setPictures).catch(() => undefined) }, [])
  useEffect(() => { if (!kit?.logo_media_id) { setLogo(null); return }; let live = true; void imageFrom(`/api/library/${kit.logo_media_id}/file`).then((i) => live && setLogo(i)).catch(() => undefined); return () => { live = false } }, [kit?.logo_media_id])
  useEffect(() => { if (source === 'library' && library === null) api.library().then(setLibrary).catch(() => setLibrary([])) }, [source, library])
  const noFaces = !!pictures?.no_faces
  const sources = SOURCES.filter((s) => (s.key !== 'frame' || (recording && !noFaces)) && (s.key !== 'ai' || pictures?.configured || pictures?.writing_model || window.__URPOST_DEMO__))

  // The speaker frame: grabbed once per moment, only when that source is chosen.
  useEffect(() => {
    if (source !== 'frame' || !recording) return
    let live = true
    setStatus(`Taking a frame at ${clock(frameAt)}…`)
    void grab(recording, frameAt).then(async (f) => {
      const img = await imageFrom(URL.createObjectURL(f.blob))
      if (live) { setFrame({ ...f, img }); setStatus(`Frame at ${clock(f.at)}`) }
    }).catch((e: unknown) => { if (live) setStatus(e instanceof Error ? e.message : 'No frame could be taken') })
    return () => { live = false }
  }, [source, recording, frameAt])

  const photo: { id: number; img: HTMLImageElement } | null =
    source === 'frame' ? (frame ? { id: FRAME, img: frame.img } : null) : source === 'ai' ? generated : source === 'library' ? bg : null
  const { w, h } = SHAPES[shape]
  const [ready, setReady] = useState(false)
  useEffect(() => { let live = true; void Promise.all(ALL.map((t) => loadFonts(t.make(w, h)))).then(() => live && setReady(true)); return () => { live = false } }, [w, h])
  const looks = useMemo(() => {
    if (!ready || !words.trim()) return []
    const list = LOOKS[source].map((k) => ALL.find((t) => t.key === k)!).filter(Boolean)
    return [0, 1, 2].map((i) => list[(page * 3 + i) % list.length]).map((t) => ({
      key: t.key, label: t.label,
      doc: candidate(t, w, h, { title: words.trim(), speaker: byline.trim(), series: '', subtitle: '' }, kit, source === 'quote' ? null : photo?.id ?? null),
    }))
  }, [ready, words, byline, source, page, kit, photo?.id, w, h]) // eslint-disable-line react-hooks/exhaustive-deps
  const images = useMemo<Images>(() => {
    const m: Images = new Map()
    if (photo) m.set(photo.id, photo.img)
    if (logo && kit?.logo_media_id) m.set(kit.logo_media_id, logo)
    return m
  }, [photo, logo, kit?.logo_media_id])
  const context = { title: words.trim(), speaker: byline.trim(), photo: photo?.id, logo: kit?.logo_media_id }
  const chosen = pick === -1 && concept && context.title
    ? { key: JSON.stringify(concept), label: concept.name, doc: compose(concept, context, w, h) }
    : looks[Math.min(pick, looks.length - 1)]
  const needPhoto = source !== 'quote' && !photo

  const makeAi = () => run(async () => {
    setStatus('Making a picture. This takes about half a minute…')
    try {
      const r = await api.makePictures(pictureRequest(prompt, pictures, SHAPES[shape].gen, 1))
      const m = r.items[0]
      if (!m) throw new Error('The picture service sent nothing back')
      setPictures(r)
      setGenerated({ id: m.id, img: await imageFrom(`/api/library/${m.id}/file`) })
      setPage(0); setPick(0)
      setStatus('Image saved in the library. Choose the original or a layout below.')
    } catch (error) {
      setStatus('')
      throw error
    }
  })

  /** Saves the chosen look as a design. A grabbed frame goes up beside it and the server keeps it as a library picture. */
  const save = async (): Promise<{ designId: number; mediaId: number }> => {
    if (!chosen) throw new Error('Choose a look first')
    const sig = JSON.stringify([chosen.key, words, byline, shape, source, photo?.id, frame?.at])
    if (!key.current || key.current.sig !== sig) key.current = { sig, value: crypto.randomUUID() }
    const picture = await exportJpeg(chosen.doc, images)
    const framed = source === 'frame' && frame
    const doc = framed ? { ...chosen.doc, bg: { ...chosen.doc.bg, media_id: chosen.doc.bg.media_id === FRAME ? null : chosen.doc.bg.media_id }, builder: { frame_seconds: frame!.at } } : chosen.doc
    const d = await api.saveDesign({ name: `Post picture: ${(c.title || words).slice(0, 60)}`, doc, picture, frame: framed ? frame!.blob : undefined, createKey: key.current.value })
    if (!d.media_id) throw new Error('The design was saved without a picture')
    return { designId: d.id, mediaId: d.media_id }
  }
  const use = (mediaId: number) => api.edit(c.id, last.body, { media_id: mediaId })

  if (designer) return (
    <Suspense fallback={<Skeleton rows={2} height={200} />}>
      <Designer designId={designer} onClose={() => setDesigner(null)} onSaved={(d) => { if (d.media_id) void run(async () => { const r = await use(d.media_id!); await onUsed(r.latest_rev) }) }} />
    </Suspense>
  )
  return (
    <div className="pp-maker stack-s">
      <label className="field"><span>Words on the picture</span>
        <textarea className="textarea" rows={2} value={words} maxLength={240} onChange={(e) => { setWords(e.target.value); if (pick !== -1) setPick(0) }} aria-label="Words on the picture" /></label>
      <label className="field"><span>Name under it (optional)</span>
        <input className="input" value={byline} maxLength={80} onChange={(e) => setByline(e.target.value)} aria-label="Name under it" /></label>
      <div className="seg pp-sources" role="group" aria-label="Picture">
        {sources.map((s) => <button key={s.key} type="button" aria-pressed={source === s.key} onClick={() => { setSource(s.key); setPage(0); setPick(0); setStatus('') }}>{s.label}</button>)}
      </div>
      <span className="faint">{SOURCES.find((s) => s.key === source)?.hint}.{noFaces && recording ? ' Speaker frames are off: the church chose pictures without faces (Settings › AI providers › Pictures).' : ''}{!window.__URPOST_DEMO__ && !pictures?.configured ? ' AI pictures need a key in Settings › AI providers › Pictures.' : ''}</span>
      {source === 'frame' && (
        <div className="cluster">
          <button type="button" className="btn sm" disabled={!frame} onClick={() => setFrameAt(Math.max(0, frameAt - 5))}>5 s earlier</button>
          <button type="button" className="btn sm" disabled={!frame} onClick={() => setFrameAt(frameAt + 5)}>5 s later</button>
          {ai?.start !== undefined && <span className="faint">The quote is said at {clock(ai.start)}.</span>}
        </div>
      )}
      {source === 'ai' && (
        <div className="stack-s">
          <PicturePrompt value={prompt} settings={pictures} words={words} busy={busy} change={next => { if (next.text !== prompt.text || next.brand !== prompt.brand) { setGenerated(null); setStatus('') }; setPrompt(next) }} />
          <div className="cluster">
            <button type="button" className="btn sm primary" disabled={busy || !canGenerate(prompt, pictures, 1)} onClick={() => void makeAi()}><Icon name="spark" size={16} />{generated ? 'Make a different AI picture' : 'Make an AI picture'}</button>
            {pictures?.configured && <span className="faint">{Math.max(0, pictures.monthly_cap - pictures.used)} left this month{pictures.no_faces ? ' · no faces' : ''}</span>}
          </div>
          {generated && <details className="workspace-fold"><summary>Original image</summary>
            <img className="pp-now" src={generated.img.src} alt={prompt.text.trim()} />
            <button type="button" className="btn sm" disabled={busy} onClick={() => void run(async () => { const r = await use(generated.id); await onUsed(r.latest_rev) })}>Use original without a layout</button>
          </details>}
        </div>
      )}
      {source === 'library' && (library === null ? <Skeleton rows={1} height={80} /> : (
        <div className="pp-lib">
          {library.filter((m) => !m.offloaded && (m.content_type === 'image/jpeg' || m.content_type === 'image/png')).slice(0, 24).map((m) => (
            <button key={m.id} type="button" aria-pressed={bg?.id === m.id} onClick={() => void imageFrom(`/api/library/${m.id}/file`).then((img) => setBg({ id: m.id, img }))} aria-label={`Use ${m.title}`}>
              <img src={`/api/library/${m.id}/file`} alt="" loading="lazy" />
            </button>
          ))}
        </div>
      ))}
      {status && <span className="muted" role="status">{status}</span>}
      <div className="cluster">
        <div className="seg" role="group" aria-label="Shape">{(Object.keys(SHAPES) as Shape[]).map((k) => <button key={k} type="button" aria-pressed={shape === k} onClick={() => setShape(k)}>{SHAPES[k].label}</button>)}</div>
      </div>
      {needPhoto ? <Notice>{source === 'frame' ? 'Taking a frame from the recording…' : source === 'ai' ? 'Make an AI picture to see the looks.' : 'Choose a picture to see the looks.'}</Notice> : !words.trim() ? <Notice>Write the words for the picture.</Notice> : (
        <>
          <DesignStudio key={shape} words={context} images={images} size={{ key: shape, w, h }}
            apply={c => { setConcept(c); setPick(-1) }} />
          {chosen && <Canvas doc={chosen.doc} images={images} big label={`Preview: ${chosen.label}`} />}
          <div className="pp-looks" role="group" aria-label="Looks">
            {looks.map((l, i) => (
              <button key={l.key + page} type="button" className="pp-look" aria-pressed={i === pick} onClick={() => setPick(i)}>
                <Canvas doc={l.doc} images={images} label="" /><span>{l.label}</span>
              </button>
            ))}
            <button type="button" className="pp-look pp-more" onClick={() => { setPage(page + 1); setPick(0) }}><span className="pp-more-mark">↻</span><span>Three more</span></button>
          </div>
        </>
      )}
      <div className="cluster">
        <button className="btn primary" disabled={busy || needPhoto || !chosen} onClick={() => void run(async () => { const s = await save(); const r = await use(s.mediaId); await onUsed(r.latest_rev) })}><Icon name="check" size={18} />Use this picture</button>
        <button className="btn" disabled={busy || needPhoto || !chosen} onClick={() => void run(async () => { const s = await save(); setDesigner(s.designId) })}><Icon name="brush" size={18} />Open in designer</button>
        {source === 'library' && bg && <button className="btn" disabled={busy} onClick={() => void run(async () => { const r = await use(bg.id); await onUsed(r.latest_rev) })}>Use the picture as it is</button>}
        <button className="btn quiet" onClick={onClose}>Cancel</button>
      </div>
      <span className="faint">Using a picture makes revision {last.rev + 1} of this post. It needs approval again before it goes out.</span>
    </div>
  )
}

/** One look, drawn by the same code that makes the saved picture. */
function Canvas({ doc, images, big = false, label }: { doc: Doc; images: Images; big?: boolean; label: string }) {
  const ref = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let live = true
    const draw = () => {
      const el = ref.current
      if (!el || !live) return
      const width = big ? 720 : 240, k = width / doc.w
      el.width = width; el.height = Math.round(doc.h * k)
      const x = el.getContext('2d')!
      x.setTransform(k, 0, 0, k, 0, 0)
      render(x, doc, images)
    }
    draw(); void loadFonts(doc).then(draw)
    return () => { live = false }
  }, [doc, images, big])
  return <canvas ref={ref} className={big ? 'pp-big' : 'pp-small'} role={label ? 'img' : undefined} aria-label={label || undefined} />
}
