import { useEffect, useRef, useState } from 'react'

export function PortraitCrop({ id, pan, change, start, end }: {
  id: number; pan: number; change: (pan: number) => void; start: number; end: number
}) {
  const video = useRef<HTMLVideoElement>(null)
  const drag = useRef<number | null>(null)
  const [ratio, setRatio] = useState(0)
  const [failed, fail] = useState(false)
  const [playing, play] = useState(false)
  const width = Math.min(1, 9 / 16 / (ratio || 1))
  const height = Math.min(1, ratio * 16 / 9)
  useEffect(() => {
    const v = video.current
    if (v && ratio) { v.pause(); v.currentTime = start }
  }, [start, ratio])
  if (failed) return <span className="muted">Source preview unavailable. Check that the recording is online before rendering.</span>
  return <div className="stack-s">
    <strong>Frame the speaker</strong>
    <div style={{ position: 'relative', overflow: 'hidden', borderRadius: 12, background: '#111', maxWidth: 600 }}>
      <video ref={video} src={`/api/library/${id}/file?inline=true`} muted playsInline preload="metadata"
        style={{ display: 'block', width: '100%' }} onError={() => fail(true)}
        onLoadedMetadata={e => setRatio(e.currentTarget.videoWidth / e.currentTarget.videoHeight)}
        onPlay={() => play(true)} onPause={() => play(false)}
        onTimeUpdate={e => { const v = e.currentTarget; if (end > start && v.currentTime >= end) { v.pause(); v.currentTime = start } }} />
      {ratio > 0 && <div style={{ position: 'absolute', inset: 0, touchAction: 'pan-y', cursor: width < 1 ? 'ew-resize' : 'default' }}
        onPointerDown={e => {
          if (!e.isPrimary || width >= 1) return
          const box = e.currentTarget.getBoundingClientRect()
          const at = (e.clientX - box.left) / box.width
          const offset = at - pan * (1 - width)
          drag.current = offset >= 0 && offset <= width ? offset : width / 2
          e.currentTarget.setPointerCapture(e.pointerId)
          change(Math.max(0, Math.min(1, (at - drag.current) / (1 - width))))
        }}
        onPointerMove={e => {
          if (drag.current === null || !e.currentTarget.hasPointerCapture(e.pointerId)) return
          const box = e.currentTarget.getBoundingClientRect()
          change(Math.max(0, Math.min(1, ((e.clientX - box.left) / box.width - drag.current) / (1 - width))))
        }} onLostPointerCapture={() => { drag.current = null }}>
        <div style={{ position: 'absolute', boxSizing: 'border-box', width: width*100+'%', height: height*100+'%',
          top: (1-height)*50+'%', left: pan*(1-width)*100+'%', border: '2px solid white', boxShadow: '0 0 0 100vmax #020914b3' }} />
      </div>}
    </div>
    {width < 1 && <>
      <small>Drag the frame or use the slider. The position stays fixed for this clip.</small>
      <input aria-label="Horizontal framing" type="range" min="0" max="1000" value={Math.round(pan*1000)}
        style={{ width: '100%', margin: 0 }} onChange={e => change(Number(e.target.value)/1000)} />
    </>}
    <div className="cluster">
      <button type="button" className="btn sm" disabled={!ratio || end <= start} onClick={() => {
        const v = video.current
        if (v) { if (playing) v.pause(); else void v.play().catch(() => play(false)) }
      }}>{playing ? 'Pause' : 'Preview movement'}</button>
      {width < 1 && <button type="button" className="btn sm" onClick={() => change(0.5)}>Center</button>}
    </div>
  </div>
}
