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
      <PageHead title="Ready for a real service?" lede="What must be set up before a church service goes out from here. This page only reads; it never starts or changes anything." />
      {error && <Notice tone="bad">{error}</Notice>}
      {!data && !error && <Skeleton />}
      {data && (
        <>
          <Notice tone={data.ready ? 'ok' : 'warn'}>{data.ready ? 'Everything here is ready.' : `${data.rows.filter((r) => r.state !== 'ok').length} of ${data.rows.length} still need attention.`}</Notice>
          <div className="list">
            {data.rows.map((r) => (
              <div key={r.key} className="row">
                <Glyph name={r.state === 'ok' ? 'check' : 'alert'} tone={TONE[r.state]} />
                <span className="row-main"><span className="row-title">{r.label}</span><span className="faint">{r.detail}</span></span>
                {r.state !== 'ok' && FIX[r.fix] ? <button className="btn sm" onClick={() => go(FIX[r.fix])}>Fix<Icon name="chevron" size={16} /></button> : <Pill tone={TONE[r.state]}>{WORD[r.state]}</Pill>}
              </div>
            ))}
          </div>
          <div><button className="btn" onClick={() => void reload()}>Check again</button></div>
        </>
      )}
    </>
  )
}
