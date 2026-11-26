import { useEffect, useState } from 'react'
import { api, can, type LiveComments } from '../api'
import { useStore } from '../store'
import { ChannelTag, Pill, Section, useDo } from '../ui'

/** Comments from YouTube and Facebook beside the service, prayer requests marked. Off until a person turns it on. */
export function LiveCommentsCard({ onAir }: { onAir: boolean }) {
  const { me } = useStore()
  const [d, setD] = useState<LiveComments | null>(null)
  const [chat, setChat] = useState('')
  const { busy, run } = useDo()
  const edit = can(me, 'schedule.edit')
  const load = async () => { try { setD(await api.liveComments()) } catch { /* keep what is shown */ } }
  useEffect(() => {
    void load()
    const t = window.setInterval(() => void load(), onAir ? 6000 : 30_000)
    return () => window.clearInterval(t)
  }, [onAir])
  if (!d) return null
  const set = (b: { on?: boolean; prayer_chat_id?: string }, done?: string) => void run(async () => { await api.liveCommentSettings(b); await load() }, done)
  const prayers = d.comments.filter((c) => c.prayer && !c.prayer_sent).length
  return (
    <Section title="Live comments" count={d.comments.length || undefined}>
      <div className="card lr-comments">
        <div className="row-flex">
          <span className="muted">YouTube and Facebook. Prayer requests are marked so none is missed.</span>
          {edit && <button className={`btn sm ${d.on ? '' : 'primary'}`} disabled={busy} onClick={() => set({ on: !d.on }, d.on ? 'Comments off' : 'Comments on')}>{d.on ? 'Turn off' : 'Turn on'}</button>}
        </div>
        {d.on && <p className="faint">YouTube chat is read every 20 seconds or slower, only while on air. Used today: {d.units_used} of {d.units_cap} units set aside (YouTube allows 10,000 a day).</p>}
        {!d.on && <p className="faint">Off. YouTube chat reads use the channel's daily quota, so it starts only when you turn it on.</p>}
        {d.on && prayers > 0 && <Pill tone="gold">{prayers} prayer request{prayers === 1 ? '' : 's'} waiting</Pill>}
        {d.on && edit && !d.prayer_chat_set && can(me, 'alerts.manage') && (
          <div className="cluster">
            <input className="input" style={{ flex: 1, minWidth: 160 }} placeholder="Prayer team Telegram chat id" value={chat} onChange={(e) => setChat(e.target.value)} />
            <button className="btn sm" disabled={busy || !chat.trim()} onClick={() => set({ prayer_chat_id: chat }, 'Saved')}>Save</button>
          </div>
        )}
        {d.on && d.comments.length === 0 && <p className="muted">Comments show up here as they arrive.</p>}
        <div className="lr-cmts">
          {d.comments.map((c) => (
            <div key={c.id} className={`lr-cmt ${c.prayer ? 'pr' : ''}`}>
              <div className="row-flex"><b className="small">{c.author || 'Someone'}</b><ChannelTag provider={c.platform} name={c.channel} size={16} /></div>
              <div>{c.text}</div>
              {(c.prayer || edit) && (
                <div className="cluster">
                  {c.prayer && <Pill tone="gold">Prayer request</Pill>}
                  {c.prayer && (c.prayer_sent ? <span className="faint">Sent to the prayer team</span>
                    : edit && <button className="btn sm" disabled={busy || !d.prayer_chat_set} title={d.prayer_chat_set ? '' : 'Set the prayer team chat first'}
                        onClick={() => void run(async () => { await api.sendPrayer(c.id); await load() }, 'Sent to the prayer team, first name only')}>Send to prayer team</button>)}
                  {edit && !c.prayer_sent && <button className="btn sm quiet" disabled={busy} onClick={() => void run(async () => { await api.markPrayer(c.id, !c.prayer); await load() })}>{c.prayer ? 'Not a prayer request' : 'Mark as prayer request'}</button>}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </Section>
  )
}
