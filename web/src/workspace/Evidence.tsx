import { call, type Content } from '../api'
import { Notice, useLoad } from '../ui'

type Proof = {
  rev: number; video_id: number; method: string; model?: string; voice?: number; start: number; end: number; kjv: boolean
  lines: { start: number; text: string }[]; references: { name: string; valid: boolean; verse: string }[]
}

export function Evidence({ item }: { item: Content }) {
  const proof = useLoad(() => call<Proof>('GET', '/api/creative/items/' + item.id + '/proof'))
  if (proof.error) return <Notice tone="warn">{proof.error}</Notice>
  const p = proof.data
  if (!p) return <span className="muted">Checking source…</span>
  return <details className="workspace-fold">
    <summary>Compare with source · Revision {p.rev} · {p.method}</summary>
    <div className="stack-s">
      <video className="studio-player" controls preload="none" playsInline src={'/api/library/' + p.video_id + '/file?inline=true#t=' + p.start + ',' + p.end} />
      <strong>Exact transcript</strong>
      {p.lines.map((s,i) => <p key={i} className="muted">{Math.floor(s.start/60)}:{String(Math.floor(s.start%60)).padStart(2,'0')} · {s.text}</p>)}
      <span className="faint">Check names, edits and questions separately. Only the transcript lines above are verbatim.
        {p.model ? ' Selected with ' + p.model + (p.voice ? ' · Voice v' + p.voice : '') : ''}</span>
      {p.references.map((ref,i) => <p className="muted" key={i}>{ref.name} · {ref.valid ? 'KJV · ' + (ref.verse || 'Chapter found') : 'Check this reference'}</p>)}
    </div>
  </details>
}
