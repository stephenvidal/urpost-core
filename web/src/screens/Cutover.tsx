import { api } from '../api'
import { useStore, type Tab } from '../store'
import { Glyph, Icon, Notice, PageHead, Pill, Skeleton, useLoad, type Tone } from '../ui'

const FIX: Record<string, Tab> = { channels: 'channels', alerts: 'alerts', services: 'services', backups: 'backups' }
const TONE: Record<string, Tone> = { ok: 'ok', warn: 'warn', todo: 'bad' }
const WORD: Record<string, string> = { ok: 'Ready', warn: 'Check', todo: 'To do' }

/** A read-only checklist: what is set up for a real church service, and where to fix what is not. */
export function CutoverScreen() {
  const { go } = useStore()
  const { data, error, reload } = useLoad(() => api.cutover())
  return (
    <>
      <PageHead eyebrow="Settings" title="Ready for a real service?" />
      {error && <Notice tone="bad">{error}</Notice>}
      {!data && !error && <Skeleton />}
      {data && (
        <>
          <Notice tone={data.ready ? 'ok' : ''}>{data.ready ? 'Everything here is ready.' : 'Some things are not ready yet. This page only reads; it never starts or changes anything.'}</Notice>
          <div className="list">
            {data.rows.map((r) => (
              <div key={r.key} className="row">
                <Glyph name={r.state === 'ok' ? 'check' : 'alert'} />
                <span className="row-main"><span className="row-title">{r.label}</span><span className="faint">{r.detail}</span>
                  <span className="cluster" style={{ marginTop: 6 }}>
                    <Pill tone={TONE[r.state]}>{WORD[r.state]}</Pill>
                    {r.state !== 'ok' && FIX[r.fix] && <button className="btn sm" onClick={() => go(FIX[r.fix])}>Open <Icon name="chevron" size={16} /></button>}
                  </span></span>
              </div>
            ))}
          </div>
          <button className="btn" onClick={() => void reload()}>Check again</button>
        </>
      )}
    </>
  )
}
