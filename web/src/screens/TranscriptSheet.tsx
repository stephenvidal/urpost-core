import { useEffect, useState } from 'react'
import { api, can, getTranscript, type Media, type Transcript } from '../api'
import { bytes, dateShort, Icon, Notice, Sheet, useDo, useLoad, useToast } from '../ui'
import { JobStatus } from './Library'
import { ReviewDone, TranscriptCheck } from './TranscriptCheck'
import { useStore } from '../store'

/** One transcript = the files made for a recording (transcript.json, captions.vtt, captions.srt). People see it once. */
export type TranscriptSet = { parentId: number; recording: Media | null; files: Media[] }

export const isTranscriptFile = (m: Media) => m.parent_id !== null && (m.filename === 'transcript.json' || m.filename.startsWith('captions.'))

const clock = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`

export type FormatId = 'txt' | 'srt' | 'vtt' | 'json'
export const FORMATS: { id: FormatId; label: string; hint: string }[] = [
  { id: 'txt', label: 'Text', hint: 'Plain words with the time of each line. For reading, notes and pasting.' },
  { id: 'srt', label: 'SRT', hint: 'Captions for video editors, Facebook and most players.' },
  { id: 'vtt', label: 'VTT', hint: 'Captions for the web, YouTube and website players.' },
  { id: 'json', label: 'JSON', hint: 'Every line with its start and end, for tools and add-ons.' },
]

/** The plain-text form, built from the timed lines (no extra file is stored for it). */
export const plainText = (t: Transcript) => t.segments.map((s) => `[${clock(s.start)}] ${s.text.trim()}`).join('\n') + '\n'

const fileFor = (set: TranscriptSet, f: FormatId) =>
  set.files.find((m) => m.filename === (f === 'json' ? 'transcript.json' : `captions.${f}`))

/** Which formats can be downloaded: text needs the timed lines (transcript.json). */
export const formatsOf = (set: TranscriptSet) => FORMATS.filter((f) => (f.id === 'txt' ? !!fileFor(set, 'json') : !!fileFor(set, f.id)))

export const transcriptTitle = (set: TranscriptSet) => (set.recording ? `Transcript · ${set.recording.title}` : 'Transcript')

const safeName = (s: string) => s.replace(/[\\/:*?"<>|]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 80) || 'transcript'

/** Pick a format, then download. Text is made in the browser from the timed lines. */
export function FormatPicker({ set }: { set: TranscriptSet }) {
  const toast = useToast()
  const avail = formatsOf(set)
  const [pick, setPick] = useState<FormatId>(avail[0]?.id ?? 'srt')
  const { busy, run } = useDo()
  if (avail.length === 0) return null
  const cur = avail.find((f) => f.id === pick) ?? avail[0]
  const base = safeName(set.recording?.title ?? 'transcript')
  const file = cur.id === 'txt' ? undefined : fileFor(set, cur.id)
  return (
    <div className="stack-s">
      <div className="seg" role="group" aria-label="Format">
        {avail.map((f) => <button key={f.id} aria-pressed={cur.id === f.id} onClick={() => setPick(f.id)}>{f.label}</button>)}
      </div>
      <p className="muted">{cur.hint}</p>
      {file
        ? <a className="btn primary" href={`/api/library/${file.id}/file`} download={`${base}.${cur.id}`}><Icon name="upload" size={18} />Download {cur.label}</a>
        : <button className="btn primary" disabled={busy} onClick={() => void run(async () => {
          const doc = fileFor(set, 'json')
          if (!doc) return
          const text = plainText(await getTranscript(doc.id))
          const url = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }))
          const a = document.createElement('a'); a.href = url; a.download = `${base}.txt`; document.body.appendChild(a); a.click(); a.remove()
          setTimeout(() => URL.revokeObjectURL(url), 1000)
          toast('Downloaded')
        })}><Icon name="upload" size={18} />Download {cur.label}</button>}
    </div>
  )
}

/** Ask the church's AI which words look misheard, then confirm or correct them (proofread.py). */
export function CheckSection({ recordingId, onChanged }: { recordingId: number; onChanged?: () => void }) {
  const st = useLoad(() => api.review(recordingId))
  const { busy, run } = useDo()
  const v = st.data
  const working = !!v?.job && (v.job.status === 'queued' || v.job.status === 'leased')
  const reload = st.reload
  useEffect(() => {
    if (!working) return
    const t = window.setInterval(() => void reload(), 4000)
    return () => window.clearInterval(t)
  }, [working, reload])
  if (!v || !v.transcript_id || (!v.addon && !v.review)) return null
  const rv = v.review
  return (
    <div className="stack-s" data-testid="check-section">
      <span className="eyebrow">Check for misheard words</span>
      {working ? <JobStatus job={v.job!} what="checked" verb="Checking the transcript" />
        : v.job?.status === 'failed' ? <Notice tone="bad">The check didn't work{v.job.error ? `: ${v.job.error}` : ''}.</Notice> : null}
      {rv?.status === 'open' && !working
        ? <TranscriptCheck key={rv.id} review={rv} recordingId={recordingId} canSave={v.can.save} canTeach={v.can.teach} onSaved={async () => { await reload(); onChanged?.() }} />
        : rv ? <ReviewDone review={rv} /> : !working && <span className="faint">{v.ai ? 'Your AI lists names, Bible books and words that look misheard, with what was most likely said.' : 'Without an AI key it lists only the words the speech tool was unsure of.'} You confirm or correct each one; fixes you keep teach the transcript for next time.</span>}
      {v.can.ask && v.addon && !working && rv?.status !== 'open' && (
        <div><button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.askReview(recordingId); await reload() }, 'Checking the transcript')}>
          <Icon name="spark" size={16} />{rv ? 'Check again' : 'Check the transcript'}</button></div>
      )}
    </div>
  )
}

/** The Studio sheet for one transcript: read it, download it in a chosen format, delete it (all its files together). */
export function TranscriptSheet({ set, tz, onClose, onOpenRecording, onChanged }: {
  set: TranscriptSet; tz: string; onClose: () => void; onOpenRecording: (m: Media) => void; onChanged: () => Promise<void>
}) {
  const { me } = useStore()
  const toast = useToast()
  const [text, setText] = useState<Transcript | null>(null)
  const [confirm, setConfirm] = useState(false)
  const [blockers, setBlockers] = useState<string[]>([])
  const { busy, run } = useDo()
  const doc = fileFor(set, 'json')
  const size = set.files.reduce((a, f) => a + f.size, 0)
  const when = set.files.reduce((a, f) => (f.created_at > a ? f.created_at : a), set.files[0]?.created_at ?? '')
  return (
    <Sheet title={transcriptTitle(set)} eyebrow="Transcript" onClose={onClose}>
      <p className="muted">{bytes(size)} · {formatsOf(set).map((f) => f.label).join(', ')} · made {dateShort(when, tz)}</p>
      {set.recording && <div><button className="btn sm quiet" onClick={() => onOpenRecording(set.recording!)}>Open the recording</button></div>}
      {doc && (
        <div className="stack-s">
          <button className="btn sm" disabled={busy} onClick={() => void run(async () => setText(await getTranscript(doc.id)))}>{text ? 'Reload' : 'Read it'}</button>
          {text && (
            <div className="transcript" style={{ maxHeight: 280, overflow: 'auto' }}>
              {text.segments.length === 0 ? <p className="muted">No speech was found.</p> : text.segments.map((s, i) => (
                <p key={i} style={{ margin: '0 0 8px' }}><span className="faint num">{clock(s.start)}</span>{'  '}{s.text}</p>
              ))}
            </div>
          )}
        </div>
      )}
      {set.recording && <CheckSection recordingId={set.recording.id} onChanged={() => { setText(null); void onChanged() }} />}
      <FormatPicker set={set} />
      {blockers.length > 0 && <Notice tone="warn"><strong>Not deleted.</strong> {blockers.join('; ')}</Notice>}
      {can(me, 'library.delete') && (
        <div className="cluster">
          {confirm
            ? <><button className="btn danger" disabled={busy} onClick={() => void run(async () => {
              const left: string[] = []
              for (const f of set.files) {
                try { await api.deleteMedia(f.id) } catch (e) { left.push(e instanceof Error ? e.message : String(e)) }
              }
              setConfirm(false)
              if (left.length) { setBlockers(left); await onChanged(); return }
              toast('Transcript deleted'); await onChanged(); onClose()
            })}>Yes, delete the transcript</button><button className="btn" onClick={() => setConfirm(false)}>Keep</button></>
            : <button className="btn danger" onClick={() => setConfirm(true)}>Delete transcript</button>}
        </div>
      )}
    </Sheet>
  )
}
