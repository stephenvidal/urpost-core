import { useState } from 'react'
import { api, can, type AiAnswer, type Content } from '../api'
import { useStore } from '../store'
import { Icon, useDo, useLoad } from '../ui'

/** Reads the recording's transcript and suggests a title and description in the church's voice. Changes nothing until
 *  a person picks one; saving still makes a new revision that an Admin approves. */
export function FromTranscript({ c, onTitle, onDesc }: { c: Content; onTitle: (t: string) => void; onDesc: (t: string) => void }) {
  const { me } = useStore()
  const st = useLoad(() => api.postAiStatus())
  const [ans, setAns] = useState<AiAnswer | null>(null)
  const { busy, run } = useDo()
  if (!can(me, 'content.write') || !st.data?.configured) return null
  return (
    <div className="wz-ai">
      <div className="cluster" style={{ justifyContent: 'space-between' }}>
        <span className="muted">Let urPost read the transcript and suggest a title and description in your church's voice.</span>
        <button type="button" className="btn sm" disabled={busy || st.data.over_cap} onClick={() => void run(async () => setAns(await api.postAi({ task: 'describe', content_id: c.id })))}><Icon name="spark" size={16} />{ans ? 'Try again' : 'Write from the transcript'}</button>
      </div>
      {st.data.over_cap && <span className="faint">This month's AI limit is reached.</span>}
      {ans && (
        <div className="stack-s">
          {!!ans.titles?.length && <><span className="eyebrow">Title ideas</span><div className="cluster">{ans.titles.map((t) => <button key={t} type="button" className="chip-btn sm" onClick={() => onTitle(t)}>{t}</button>)}</div></>}
          {ans.text && <><span className="eyebrow">Description</span><p className="wz-desc">{ans.text}</p>
            <div className="cluster"><button type="button" className="btn sm primary" onClick={() => onDesc(ans.text + (ans.tags?.length ? `\n\n${ans.tags.join(' ')}` : ''))}>Use this description</button>{!!ans.gaps?.length && <span className="faint">Fill in: {ans.gaps.join(', ')}</span>}</div></>}
        </div>
      )}
    </div>
  )
}
