import { useState } from 'react'
import { api, can, type AiAnswer, type Content, type TranscriptSource } from '../api'
import { useStore } from '../store'
import { Icon, useDo, useLoad } from '../ui'
import { clockAt } from './Blackouts'
import './FromTranscript.css'

function Sources({ source, brand }: { source: TranscriptSource; brand: number | null }) {
  const [listen, setListen] = useState<TranscriptSource['evidence'][number] | null>(null)
  return (
    <div className="stack-s">
      <span className="faint">Revision {source.rev} · {source.recording} · {source.included} transcript lines{source.omitted ? ` · ${source.omitted} hidden, cut or untimed lines left out` : ''}{brand ? ` · Voice ${brand}` : ''}</span>
      {source.truncated && <span className="muted">This transcript was long. Only the first part was used.</span>}
      {source.evidence.length > 0 ? (
        <details className="transcript-source" onToggle={(e) => { if (!e.currentTarget.open) setListen(null) }}>
          <summary>Check the original words ({source.evidence.length})</summary>
          <div className="list">
            {source.evidence.map((e) => <button key={e.start} type="button" className="row" aria-pressed={listen === e} onClick={() => setListen(e === listen ? null : e)}>
              <Icon name="play" size={16} /><span className="row-main"><b className="num">{clockAt(e.start)}</b><span>“{e.text}”</span></span>
            </button>)}
          </div>
          {listen && <audio key={listen.start} controls preload="metadata" aria-label="Source recording"
            src={`/api/library/${source.recording_id}/file?inline=true#t=${listen.start},${listen.end}`} />}
        </details>
      ) : <span className="faint">No verbatim excerpts matched. Check the wording against the recording.</span>}
    </div>
  )
}

type Previous = { before: string; after: string }

/** Suggestions stay separate from the person's words. Undo never replaces edits made after a suggestion. */
export function FromTranscript({ c, title, description, onTitle, onDesc }: {
  c: Content; title: string; description: string; onTitle: (t: string) => void; onDesc: (t: string) => void
}) {
  const { me } = useStore()
  const st = useLoad(() => api.postAiStatus())
  const [ans, setAns] = useState<AiAnswer | null>(null)
  const [oldTitle, setOldTitle] = useState<Previous | null>(null)
  const [oldDesc, setOldDesc] = useState<Previous | null>(null)
  const { busy, run } = useDo()
  if (!can(me, 'content.write') || !st.data?.configured) return null
  const draft = (ans?.text || '') + (ans?.tags?.length ? `\n\n${ans.tags.join(' ')}` : '')
  const ask = () => run(async () => {
    setAns(null)
    setAns(await api.postAi({ task: 'describe', content_id: c.id, expected_rev: c.latest_rev }))
  })
  return (
    <div className="wz-ai transcript-help">
      <div className="spread">
        <span className="muted">Suggest a title and description from the available transcript. Hidden sections and cuts are left out.</span>
        <button type="button" className="btn sm" disabled={busy || st.data.over_cap} onClick={() => void ask()}><Icon name="spark" size={16} />{busy ? 'Reading…' : ans ? 'Try again' : 'Write from the transcript'}</button>
      </div>
      {st.data.over_cap && <span className="faint">This month's AI limit is reached.</span>}
      {ans && (
        <div className="stack-s">
          {ans.source && <Sources source={ans.source} brand={ans.brand_rev} />}
          {!!ans.titles?.length && <>
            <span className="eyebrow">Title ideas</span>
            <div className="stack-s">{ans.titles.map((t) => <button key={t} type="button" className="suggested-title" aria-pressed={title === t} onClick={() => {
              if (title !== t) { setOldTitle({ before: oldTitle?.after === title ? oldTitle.before : title, after: t }); onTitle(t) }
            }}>{t}</button>)}</div>
          </>}
          {ans.text && <><span className="eyebrow">Description</span><p className="wz-desc">{ans.text}</p>
            {!!ans.tags?.length && <span className="muted">{ans.tags.join(' ')}</span>}
            <div className="cluster"><button type="button" className="btn sm primary" disabled={description === draft || draft.length > 5000}
              onClick={() => { setOldDesc({ before: description, after: draft }); onDesc(draft) }}>Use this description</button>
              {!!ans.gaps?.length && <span className="faint">Fill in {ans.gaps.join(', ')}</span>}
              {draft.length > 5000 && <span className="faint">This suggestion is longer than 5,000 characters. Try again.</span>}
            </div></>}
        </div>
      )}
      {(oldTitle?.after === title || oldDesc?.after === description) && <div className="cluster">
        {oldTitle?.after === title && <button type="button" className="btn sm" onClick={() => { onTitle(oldTitle.before); setOldTitle(null) }}>Undo title</button>}
        {oldDesc?.after === description && <button type="button" className="btn sm" onClick={() => { onDesc(oldDesc.before); setOldDesc(null) }}>Undo description</button>}
      </div>}
    </div>
  )
}
