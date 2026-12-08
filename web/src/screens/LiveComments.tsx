import { useEffect, useState } from 'react'
import { api, can, type LiveCommentRow, type LiveComments } from '../api'
import { useStore } from '../store'
import { ChannelTag, Icon, Notice, Pill, Section, useDo } from '../ui'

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
        {d.on && <p className="faint">YouTube chat is read every 20 seconds or slower, only while on air. Used today: {d.units_used} of {d.units_cap} units set aside (YouTube allows 10,000 a day). A reply on YouTube uses {d.reply_units ?? 50}; Facebook replies are free.</p>}
        {!d.on && <p className="faint">Off. YouTube chat reads use the channel's daily quota, so it starts only when you turn it on.</p>}
        {d.on && prayers > 0 && <Pill tone="gold">{prayers} prayer request{prayers === 1 ? '' : 's'} waiting</Pill>}
        {d.on && edit && !d.prayer_chat_set && can(me, 'alerts.manage') && (
          <div className="cluster">
            <input className="input" style={{ flex: 1, minWidth: 160 }} placeholder="Prayer team Telegram chat id" value={chat} onChange={(e) => setChat(e.target.value)} />
            <button className="btn sm" disabled={busy || !chat.trim()} onClick={() => set({ prayer_chat_id: chat }, 'Saved')}>Save</button>
          </div>
        )}
        {d.on && (d.readers || []).filter((r) => !r.ok).map((r) => (
          <Notice key={r.destination_id} tone="warn">{r.channel}: {r.detail}</Notice>
        ))}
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
              <Reply c={c} edit={edit} open={!!d.can_reply} onDone={load} />
            </div>
          ))}
        </div>
      </div>
    </Section>
  )
}

const PLACE: Record<string, string> = { youtube: 'YouTube chat', facebook: 'Facebook' }
const YT_MAX = 200

/** One reply to one comment, sent where the comment was written: YouTube chat as the channel (naming the person,
 * since chat has no threads), or under the Facebook comment as the Page. Sent once; an unclear answer waits for a
 * person to check the chat before it can be sent again. */
function Reply({ c, edit, open, onDone }: { c: LiveCommentRow; edit: boolean; open: boolean; onDone: () => Promise<void> }) {
  const [writing, setWriting] = useState(false)
  const [text, setText] = useState('')
  const { busy, run } = useDo()
  const r = c.reply
  const yt = c.platform === 'youtube'
  const who = (c.author || '').replace(/^@/, '')
  const shown = yt && who ? `@${who} ${text.trim()}` : text.trim()
  const left = YT_MAX - shown.length
  const bare = (t: string) => (who && t.startsWith(`@${who} `) ? t.slice(who.length + 2) : t)
  const send = (checked = false) => void run(async () => {
    try { await api.replyComment(c.id, text || r?.text || '', checked) }
    finally { await onDone() }
    setWriting(false); setText('')
  }, `Replied on ${PLACE[c.platform] ?? c.platform}`)
  if (r?.state === 'sent') return <div className="lr-reply sent"><span className="faint">You replied on {PLACE[c.platform] ?? c.platform}</span><div>{r.text}</div></div>
  if (r?.state === 'sending') return <div className="lr-reply"><span className="faint">Sending your reply…</span></div>
  if (!edit || !(c.platform in PLACE)) return null
  if (r?.state === 'unknown') {
    return (
      <div className="lr-reply warn" role="status">
        <b className="small">Your reply may have gone out</b>
        <span className="faint">{r.error}</span>
        <div>{r.text}</div>
        {open && <div className="cluster"><button className="btn sm" disabled={busy} onClick={() => send(true)}>It isn't there, send it</button></div>}
      </div>
    )
  }
  if (!open) return null
  if (!writing) {
    return (
      <div className="cluster">
        {r?.state === 'failed' && <span className="lr-err small">Not sent: {r.error}</span>}
        <button className="btn sm quiet" onClick={() => { setWriting(true); if (r?.state === 'failed' && !text) setText(bare(r.text)) }}>
          <Icon name="send" size={16} />{r?.state === 'failed' ? 'Try the reply again' : 'Reply'}
        </button>
      </div>
    )
  }
  return (
    <div className="lr-reply">
      <label className="small" htmlFor={`rp-${c.id}`}>Reply on {PLACE[c.platform]}{yt && who ? `, starting with @${who}` : `, under ${who || 'their'} comment`}</label>
      <textarea id={`rp-${c.id}`} className="input" rows={2} autoFocus value={text} maxLength={yt ? YT_MAX : 8000} onChange={(e) => setText(e.target.value)} placeholder={yt ? 'Short and kind: everyone in the chat sees it' : 'Everyone watching sees it'} />
      <div className="row-flex">
        <span className={`faint num ${yt && left < 0 ? 'lr-err' : ''}`}>{yt ? `${left} left` : 'Posted as the Page'}</span>
        <div className="cluster">
          <button className="btn sm quiet" disabled={busy} onClick={() => { setWriting(false); setText('') }}>Cancel</button>
          <button className="btn sm primary" disabled={busy || !text.trim() || (yt && left < 0)} onClick={() => send()}>Send reply</button>
        </div>
      </div>
    </div>
  )
}
