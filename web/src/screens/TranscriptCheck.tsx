import { useEffect, useMemo, useRef, useState } from 'react'
import { api, type ReviewDecision, type ReviewItem, type TranscriptReview } from '../api'
import { Icon, Notice, Pill, useDo } from '../ui'

const KIND: Record<ReviewItem['kind'], string> = { name: 'Name', scripture: 'Scripture', word: 'Word', unclear: 'Not sure' }
const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

type Pick = { action: 'accept' | 'keep' | null; text: string; remember: boolean }

/** The line with the doubted words marked, so a person sees them in their sentence. */
function Line({ line, heard }: { line: string; heard: string }) {
  const at = line.toLowerCase().indexOf(heard.toLowerCase())
  if (!line) return null
  if (at < 0) return <p className="tc-line">{line}</p>
  return <p className="tc-line">{line.slice(0, at)}<mark>{line.slice(at, at + heard.length)}</mark>{line.slice(at + heard.length)}</p>
}

/** What saving did, in words. */
export function ReviewDone({ review }: { review: TranscriptReview }) {
  const r = review.result ?? {}
  const taught = [...(r.taught?.added ?? []), ...(r.taught?.changed ?? [])]
  if (review.status === 'clean') return <span className="faint">Transcript checked: nothing looked misheard.</span>
  return (
    <span className="faint" data-testid="review-done">
      Transcript checked. {r.applied ? `Corrected ${r.applied} place${r.applied === 1 ? '' : 's'}` : 'Kept as heard'}
      {r.also ? `, and ${r.also} more where the same words came up` : ''}.
      {taught.length > 0 && ` Added to Brand voice › Transcript fixes: ${taught.join(', ')}. Approve the brand voice and new transcripts are corrected by themselves.`}
      {!!r.teach_skipped && ' Only someone who edits the brand voice can add fixes to it.'}
      {!!r.missed?.length && ` Couldn't change: ${r.missed.join(', ')}.`}
    </span>
  )
}

/** One check of a transcript: for each place, listen, then use the suggestion (or type what was said) or keep it. */
export function TranscriptCheck({ review, recordingId, canSave, canTeach, onSaved }: {
  review: TranscriptReview; recordingId: number; canSave: boolean; canTeach: boolean; onSaved: () => Promise<void> | void
}) {
  const [picks, setPicks] = useState<Record<number, Pick>>(() =>
    Object.fromEntries(review.items.map((i) => [i.id, { action: null, text: i.suggest, remember: i.remember }])))
  const { busy, run } = useDo()
  const audio = useRef<HTMLAudioElement>(null)
  const stopAt = useRef<number | null>(null)
  const [playing, setPlaying] = useState<number | null>(null)
  useEffect(() => {
    const a = audio.current
    if (!a) return
    const tick = () => { if (stopAt.current !== null && a.currentTime >= stopAt.current) { a.pause(); stopAt.current = null; setPlaying(null) } }
    a.addEventListener('timeupdate', tick)
    return () => a.removeEventListener('timeupdate', tick)
  }, [])
  const listen = (i: ReviewItem) => {
    const a = audio.current
    if (!a) return
    if (playing === i.id) { a.pause(); setPlaying(null); return }
    a.currentTime = Math.max(0, i.start - 1.5)
    stopAt.current = i.end + 1.2
    setPlaying(i.id)
    void a.play().catch(() => setPlaying(null))
  }
  const set = (id: number, p: Partial<Pick>) => setPicks((x) => ({ ...x, [id]: { ...x[id], ...p } }))
  const decided = useMemo(() => review.items.filter((i) => picks[i.id]?.action).length, [picks, review.items])
  const withSuggestion = review.items.filter((i) => i.suggest)
  const save = () => void run(async () => {
    const decisions: ReviewDecision[] = review.items.map((i) => {
      const p = picks[i.id]
      return p.action === 'accept' ? { id: i.id, action: 'accept', text: p.text.trim(), remember: canTeach && p.remember } : { id: i.id, action: 'keep' }
    })
    await api.saveReview(review.id, decisions)
    await onSaved()
  }, review.then_content_id ? 'Transcript corrected. The cinematic version is on its way' : 'Transcript corrected')

  return (
    <div className="stack-s" data-testid="transcript-check">
      <audio ref={audio} src={`/api/library/${recordingId}/file`} preload="none" onPause={() => setPlaying(null)} />
      <p className="muted" style={{ margin: 0 }}>
        {review.items.length} place{review.items.length === 1 ? '' : 's'} to confirm before the video is made.
        {review.model ? ' Suggestions come from your AI; ' : ' No AI key, so these are only '}
        {review.model ? '“Not sure” means the speech tool doubted itself.' : 'the words the speech tool doubted.'} Nothing changes until you save.
      </p>
      {canSave && withSuggestion.length > 1 && (
        <div><button className="btn sm quiet" onClick={() => setPicks((x) => Object.fromEntries(Object.entries(x).map(([k, p]) => {
          const it = review.items.find((i) => i.id === Number(k))!
          return [k, it.suggest ? { ...p, action: 'accept', text: p.text || it.suggest } : p]
        })))}>Use all {withSuggestion.length} suggestions</button></div>
      )}
      <ol className="tc-list">
        {review.items.map((i) => {
          const p = picks[i.id]
          return (
            <li key={i.id} className={`tc-item ${p.action ?? ''}`}>
              <div className="cluster" style={{ justifyContent: 'space-between' }}>
                <span className="cluster" style={{ gap: 6 }}><Pill tone={i.kind === 'unclear' ? 'warn' : 'gold'}>{KIND[i.kind]}</Pill><span className="faint num">{clock(i.start)}</span></span>
                <button className="btn sm quiet" aria-label={playing === i.id ? 'Stop' : `Listen at ${clock(i.start)}`} onClick={() => listen(i)}>
                  <Icon name={playing === i.id ? 'x' : 'mic'} size={16} />{playing === i.id ? 'Stop' : 'Listen'}</button>
              </div>
              <Line line={i.line} heard={i.heard} />
              {i.why && <span className="faint">{i.why}</span>}
              {canSave && (
                <>
                  <div className="tc-fix">
                    <label className="faint" htmlFor={`tc-${i.id}`}>Really said</label>
                    <input id={`tc-${i.id}`} className="input" value={p.text} placeholder={i.heard}
                      onChange={(e) => set(i.id, { text: e.target.value, action: e.target.value.trim() ? 'accept' : p.action })} />
                  </div>
                  <div className="cluster" style={{ flexWrap: 'wrap' }}>
                    <div className="seg" role="group" aria-label={`Decide “${i.heard}”`}>
                      <button aria-pressed={p.action === 'accept'} disabled={!p.text.trim()} onClick={() => set(i.id, { action: 'accept' })}>Use this</button>
                      <button aria-pressed={p.action === 'keep'} onClick={() => set(i.id, { action: 'keep' })}>Keep as heard</button>
                    </div>
                    {canTeach && p.action === 'accept' && (
                      <label className="cluster faint" style={{ gap: 6, cursor: 'pointer' }}>
                        <input type="checkbox" checked={p.remember} onChange={(e) => set(i.id, { remember: e.target.checked })} style={{ accentColor: 'var(--brand)' }} />
                        Remember for next time
                      </label>
                    )}
                  </div>
                </>
              )}
            </li>
          )
        })}
      </ol>
      {canSave ? (
        <div className="cluster" style={{ flexWrap: 'wrap' }}>
          <button className="btn primary" disabled={busy} onClick={save}><Icon name="check" size={18} />
            {review.then_content_id ? 'Save and make the video' : 'Save corrections'}</button>
          <span className="faint">{decided} of {review.items.length} decided. Any left are kept as heard.</span>
        </div>
      ) : <Notice>Someone who can edit the library confirms these.</Notice>}
    </div>
  )
}
