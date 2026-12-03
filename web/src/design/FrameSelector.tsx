import { useEffect, useRef, useState } from 'react'

export type CapturedFrame = { blob: Blob; at: number; suggested?: boolean }
const time = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

export async function seek(video: HTMLVideoElement, at: number): Promise<void> {
  if (Math.abs(video.currentTime - at) < .01 && video.readyState >= 2 && !video.seeking) return
  await new Promise<void>((resolve, reject) => {
    const done = () => { cleanup(); resolve() }
    const fail = () => { cleanup(); reject(new Error('This recording could not be decoded. Choose another recording or a library image.')) }
    const timer = window.setTimeout(fail, 8000)
    const cleanup = () => { clearTimeout(timer); video.removeEventListener('seeked', done); video.removeEventListener('error', fail) }
    video.addEventListener('seeked', done, { once: true }); video.addEventListener('error', fail, { once: true })
    video.currentTime = at
  })
}

export async function capture(video: HTMLVideoElement): Promise<Blob | null> {
  const sample = document.createElement('canvas'); sample.width = 64; sample.height = 36
  const s = sample.getContext('2d')!; s.drawImage(video, 0, 0, 64, 36)
  const data = s.getImageData(0, 0, 64, 36).data
  let light = 0
  for (let i = 0; i < data.length; i += 4) light += (data[i] + data[i + 1] + data[i + 2]) / 3
  if (light / (data.length / 4) < 18) return null
  // Keep the whole frame so crop controls can reveal edges of non-16:9 footage.
  const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight))
  const c = document.createElement('canvas'); c.width = Math.max(1, Math.round(video.videoWidth * scale)); c.height = Math.max(1, Math.round(video.videoHeight * scale))
  c.getContext('2d')!.drawImage(video, 0, 0, c.width, c.height)
  return await new Promise(resolve => c.toBlob(resolve, 'image/jpeg', .85))
}

export default function FrameSelector({ id, onFrame, onPending }: { id: number; onFrame: (frame: CapturedFrame) => void; onPending: (pending: boolean) => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const serial = useRef(Promise.resolve())
  const generation = useRef(0)
  const onFrameRef = useRef(onFrame); onFrameRef.current = onFrame
  const [duration, setDuration] = useState(0), [at, setAt] = useState(0), [status, setStatus] = useState('Loading recording…')
  const [samples, setSamples] = useState<{ at: number; url: string; blob: Blob }[]>([])
  const [selected, setSelected] = useState<number | null>(null)
  const urls = useRef<string[]>([])
  useEffect(() => () => { generation.current++; urls.current.forEach(URL.revokeObjectURL) }, [])
  const sample = (requested: number, generationId: number, automatic: boolean, firstSuitable?: (frame: CapturedFrame) => void) => {
    serial.current = serial.current.catch(() => {}).then(async () => {
      const v = video.current
      if (!v || generation.current !== generationId) return
      await seek(v, requested)
      if (generation.current !== generationId) return
      const blob = await capture(v)
      if (generation.current !== generationId) return
      if (!blob) { if (!automatic) { onPending(false); setStatus('This frame is too dark. Choose another moment.') }; return }
      if (automatic) {
        const url = URL.createObjectURL(blob); urls.current.push(url)
        setSamples(old => [...old, { at: requested, url, blob }])
        firstSuitable?.({ at: requested, blob })
      } else { setSelected(requested); setStatus(`Frame selected at ${time(requested)}.`); onFrameRef.current({ blob, at: requested }) }
    }).catch((e: unknown) => { if (generation.current === generationId) { if (!automatic) onPending(false); setStatus(e instanceof Error ? e.message : 'Could not read this recording.') } })
    return serial.current
  }
  const loaded = () => {
    const v = video.current!
    if (!Number.isFinite(v.duration) || !v.duration || !v.videoWidth || !v.videoHeight) { setStatus('This recording is not supported. Choose another recording or a library image.'); return }
    setDuration(v.duration); setStatus('Choose a suggested frame or seek to another moment.')
    const gen = ++generation.current
    let suggested = false
    void (async () => {
      for (const fraction of [.15, .35, .55, .75]) {
        if (generation.current !== gen) return
        await sample(Math.max(0, Math.min(v.duration - .05, v.duration * fraction)), gen, true, frame => {
          if (suggested) return
          suggested = true
          setAt(frame.at); setSelected(frame.at); onFrameRef.current({ ...frame, suggested: true })
        })
      }
      if (generation.current === gen) setStatus(suggested ? 'Preview uses the suggested frame. Choose another moment below.' : 'No usable frame was found automatically. Choose a different moment, recording, or library image.')
    })()
  }
  const change = (n: number) => { onPending(true); setAt(n); const gen = ++generation.current; setStatus('Finding frame…'); void sample(n, gen, false) }
  return <div className="tb-frame">
    <video ref={video} src={`/api/library/${id}/file`} preload="auto" muted playsInline onLoadedMetadata={loaded} onError={() => setStatus('Recording unavailable or unsupported. Choose another recording or a library image.')} />
    <p className="tb-note" role="status">{status}</p>
    {samples.length > 0 && <div className="tb-samples" aria-label="Suggested frames">{samples.map(s => <button key={s.url} type="button" aria-pressed={selected === s.at} onClick={() => { onPending(true); generation.current++; setAt(s.at); setSelected(s.at); setStatus(`Frame selected at ${time(s.at)}.`); onFrameRef.current({ blob: s.blob, at: s.at }) }}><img src={s.url} alt="" /><span>{time(s.at)}</span></button>)}</div>}
    {duration > 0 && <label className="tb-field"><span>Choose a moment · {time(at)}</span><input type="range" min="0" max={Math.max(0, duration - .05)} step="0.1" value={at} onChange={e => change(Number(e.target.value))} /></label>}
  </div>
}
