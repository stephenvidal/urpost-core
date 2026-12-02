import { useMemo, useRef, useState } from 'react'
import { api, type Media, type ProgramSlot } from '../api'
import { sendFile } from '../upload'
import { Empty, Icon, Notice, PageHead, Section, Sheet, Skeleton, useDo, useLoad } from '../ui'

const BOX = { width: 20, height: 20, marginTop: 2, accentColor: 'var(--brand)' } as const
const ROLE = {
  intro: { name: 'Intro', lede: 'Plays first, before the service.', empty: 'No intro yet. Each service plays the intro already in its recording.' },
  closing: { name: 'Closing', lede: 'Plays last, after the service ends. Usually a slide that says where to find you.', empty: 'No closing yet. Services end when the recording ends.' },
} as const

export const clockOf = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`
const isVideo = (m: Media) => m.kind === 'recording' || m.kind === 'clip' || (m.content_type || '').startsWith('video/')
const isPicture = (m: Media) => m.kind === 'image' || (m.content_type || '').startsWith('image/')

/** Settings › Intro and closing: one video or picture for each, played around every live service without re-making it. */
export function IntroClosingScreen() {
  const s = useLoad(() => api.programSettings())
  const { busy, run } = useDo()
  const [picking, setPicking] = useState<'intro' | 'closing' | null>(null)
  const v = s.data
  const edit = !!v?.can_edit
  const save = (b: Parameters<typeof api.saveProgram>[0], msg: string) => run(async () => { await api.saveProgram(b); await s.reload(); return true }, msg)
  return (
    <>
      <PageHead title="Intro and closing" lede="Your church's own intro and closing, played around every live service: the intro, then the service, then the closing. The service video itself is never re-made, so you can change these any time." />
      {v === undefined || v === null ? <Skeleton rows={3} /> : (
        <>
          {(['intro', 'closing'] as const).map((role) => (
            <Section key={role} title={ROLE[role].name}>
              <SlotCard role={role} slot={v[role]} edit={edit} busy={busy}
                onChoose={() => setPicking(role)}
                onClear={() => void save(role === 'intro' ? { intro_media_id: null } : { closing_media_id: null }, `${ROLE[role].name} removed`)}
                onSeconds={(n) => void save(role === 'intro' ? { intro_seconds: n } : { closing_seconds: n }, `The ${role} picture stays up ${n} seconds`)} />
            </Section>
          ))}
          <Section title="New services">
            <div className="list">
              {([['own', 'Keep the intro already in the recording', 'Nothing is cut. The intro above is not played, so viewers never see two intros. Best for services that already start with your intro.'],
                ['slot', 'Use the intro from here', 'The intro above plays, and the service starts where the message begins (found from the transcript), so the old intro is skipped.']] as const).map(([k, label, hint]) => (
                <label key={k} className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
                  <input type="radio" name="intro_default" style={BOX} checked={v.intro_default === k} disabled={!edit || busy}
                    onChange={() => void save({ intro_default: k }, k === 'own' ? 'New services keep their own intro' : 'New services use the intro from here')} />
                  <span className="row-main"><span className="row-title">{label}</span><span className="faint">{hint}</span></span>
                </label>
              ))}
            </div>
            <p className="faint">Each service can choose differently on its own sheet (Posts › the service › Intro and closing), and set exactly where it starts.</p>
          </Section>
          <Section title="How it works">
            <ul className="muted" style={{ margin: 0, paddingLeft: 18 }}>
              <li>The intro and closing are fitted to each service's picture size and sound once, ahead of time (when the service is set up on the platforms, and again at each pre-flight check).</li>
              <li>The service itself plays exactly as approved. When it skips its own intro, the start moves back to the nearest clean cut, so the first words are never cut off.</li>
              <li>If a piece isn't ready when the service goes live, it is left out and the receipt says so. Without the new intro, the recording plays from its first second.</li>
              <li>A service already on air keeps the order it started with.</li>
            </ul>
          </Section>
          {!edit && <p className="muted">Only an owner or admin changes these.</p>}
        </>
      )}
      {picking && <SlotPicker role={picking} current={v?.[picking].media_id ?? null} onClose={() => setPicking(null)}
        onUse={async (m) => { if (await save(picking === 'intro' ? { intro_media_id: m.id } : { closing_media_id: m.id }, `${ROLE[picking].name} set: ${m.title}`)) setPicking(null) }} />}
    </>
  )
}

function SlotCard({ role, slot, edit, busy, onChoose, onClear, onSeconds }: {
  role: 'intro' | 'closing'; slot: ProgramSlot; edit: boolean; busy: boolean; onChoose: () => void; onClear: () => void; onSeconds: (n: number) => void
}) {
  const [secs, setSecs] = useState('')
  const m = slot.media
  return (
    <div className="stack-s" data-testid={`slot-${role}`}>
      <p className="faint" style={{ margin: 0 }}>{ROLE[role].lede} A video plays in full; a picture stays up for the time you set.</p>
      {m ? (
        <div className="card stack-s" style={{ padding: '.75rem' }}>
          <div className="clip-frame" style={{ aspectRatio: '16 / 9', width: '100%', maxWidth: 520, background: '#000' }}>
            {slot.image
              ? <img src={`/api/library/${m.id}/file?inline=true`} alt={m.alt || m.title} style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
              : <video src={`/api/library/${m.id}/file?inline=true#t=1`} controls playsInline preload="metadata" style={{ width: '100%', height: '100%' }} />}
          </div>
          <span className="row-title">{m.title}</span>
          <span className="faint">{slot.image ? `Picture, on screen for ${slot.seconds} seconds` : `Video${slot.length_s ? `, ${clockOf(slot.length_s)}` : ''}`}</span>
          {slot.missing && <Notice tone="warn">This file isn't on the server any more (removed, or moved to the NAS), so it is left out until you choose another.</Notice>}
          {slot.image && edit && (
            <span className="cluster" style={{ gap: 8, alignItems: 'center' }}>
              <input className="input" type="number" min={2} max={120} inputMode="numeric" style={{ width: 96 }} aria-label={`How long the ${role} picture stays up, in seconds`}
                value={secs || slot.seconds} disabled={busy} onChange={(e) => setSecs(e.target.value)} />
              <span className="faint">seconds</span>
              <button className="btn sm" disabled={busy || !secs || Number(secs) === slot.seconds || !(Number(secs) >= 2 && Number(secs) <= 120)}
                onClick={() => { onSeconds(Number(secs)); setSecs('') }}>Save</button>
            </span>
          )}
          {edit && <div className="cluster"><button className="btn sm" disabled={busy} onClick={onChoose}><Icon name="edit" size={16} />Change</button>
            <button className="btn sm quiet danger" disabled={busy} onClick={onClear}>Remove</button></div>}
        </div>
      ) : (
        <div className="card stack-s" style={{ padding: '.75rem' }}>
          <span className="faint">{ROLE[role].empty}</span>
          {edit && <div><button className="btn primary sm" disabled={busy} onClick={onChoose}><Icon name="plus" size={16} />Choose a video or picture</button></div>}
        </div>
      )}
    </div>
  )
}

/** A video or picture from the library, or a new upload (videos go up in pieces, like Studio › Files). */
function SlotPicker({ role, current, onClose, onUse }: { role: 'intro' | 'closing'; current: number | null; onClose: () => void; onUse: (m: Media) => Promise<void> }) {
  const lib = useLoad(() => api.library())
  const [q, setQ] = useState('')
  const [picked, setPicked] = useState<Media | null>(null)
  const [added, setAdded] = useState<Media[]>([])
  const [progress, setProgress] = useState<number | null>(null)
  const [error, setError] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const abort = useRef<AbortController | null>(null)
  const all = useMemo(() => {
    const rows = (lib.data ?? []).filter((m) => (isVideo(m) && !m.parent_id && !(m.content_type || '').startsWith('audio/')) || isPicture(m))
      .filter((m) => !m.offloaded)
    return [...added, ...rows.filter((m) => !added.some((a) => a.id === m.id))]
  }, [lib.data, added])
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase()
    return t ? all.filter((m) => `${m.title} ${m.filename}`.toLowerCase().includes(t)) : all
  }, [all, q])
  const upload = async (f?: File) => {
    if (!f) return
    const pic = f.type.startsWith('image/')
    if (!pic && !f.type.startsWith('video/') && !/\.(mp4|mov|mkv|webm|m4v)$/i.test(f.name)) { setError('Choose a video (MP4, MOV) or a picture (PNG, JPEG).'); return }
    setError(''); setProgress(0)
    abort.current = new AbortController()
    try {
      const m = pic ? await api.upload(f, f.name, 'image') : await sendFile(f, 'recording', (p) => setProgress(p.total ? p.sent / p.total : 0), abort.current.signal)
      setAdded((a) => [m, ...a]); setPicked(m)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setProgress(null) }
  }
  return (
    <Sheet title={`Choose the ${role}`} eyebrow="Intro and closing" onClose={() => { abort.current?.abort(); onClose() }}>
      <div className="stack">
        <input className="input" type="search" placeholder="Search videos and pictures" aria-label="Search videos and pictures" value={q} onChange={(e) => setQ(e.target.value)} />
        {lib.data === undefined ? <Skeleton rows={2} /> : shown.length === 0
          ? <Empty icon="video" title={all.length ? 'Nothing matches' : 'No videos or pictures yet'}>{all.length ? 'Try another word.' : 'Upload your intro video or closing slide.'}</Empty>
          : <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(8.5rem, 1fr))', gap: '.6rem', maxHeight: '45vh', overflow: 'auto' }}>
            {shown.map((m) => (
              <button key={m.id} type="button" className="tile" aria-pressed={picked?.id === m.id} title={m.title} onClick={() => setPicked(m)}
                style={{ outline: picked?.id === m.id ? '3px solid var(--brand)' : m.id === current ? '2px dashed var(--brand)' : 'none', padding: '.3rem', textAlign: 'left' }}>
                <span style={{ display: 'grid', placeItems: 'center', width: '100%', aspectRatio: '16 / 9', background: '#000', borderRadius: 6, overflow: 'hidden', color: '#fff' }}>
                  {isPicture(m)
                    ? <img src={`/api/library/${m.id}/file?inline=true`} alt={m.alt || m.title} loading="lazy" style={{ width: '100%', height: '100%', objectFit: 'contain' }} />
                    : <video src={`/api/library/${m.id}/file?inline=true#t=1`} preload="metadata" muted playsInline style={{ width: '100%', height: '100%', objectFit: 'cover' }} />}
                </span>
                <span className="faint" style={{ display: 'block', fontSize: '.75rem', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{m.id === current ? 'Current · ' : ''}{isPicture(m) ? 'Picture · ' : 'Video · '}{m.title}</span>
              </button>
            ))}
          </div>}
        {progress !== null && <div className="stack-s"><span className="faint">Uploading… {Math.round(progress * 100)}%</span><progress max={1} value={progress} style={{ width: '100%' }} /></div>}
        {error && <span className="bad-ink" role="alert">{error}</span>}
        <div className="cluster">
          <button type="button" className="btn primary" disabled={!picked || progress !== null} onClick={() => picked && void onUse(picked)}>Use as the {role}</button>
          <button type="button" className="btn" disabled={progress !== null} onClick={() => file.current?.click()}><Icon name="upload" size={16} />Upload</button>
          <input ref={file} type="file" accept="video/*,image/*" hidden onChange={(e) => { void upload(e.target.files?.[0]); e.currentTarget.value = '' }} />
          <button type="button" className="btn quiet" onClick={() => { abort.current?.abort(); onClose() }}>Cancel</button>
        </div>
      </div>
    </Sheet>
  )
}

