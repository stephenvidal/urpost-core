import { useState } from 'react'
import { api, can, type ShareLink, type ShareMode, type ShareTarget } from '../api'
import { useStore } from '../store'
import { Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Sheet, Skeleton, dateLong, dateShort, timeOf, useDo, useLoad, useToast } from '../ui'

const DAYS = [3, 7, 14, 30] as const

const WHAT: Record<ShareTarget['kind'], string> = {
  media: 'Anyone with the link can watch, listen to or look at this file without signing in.',
  post: 'The link shows one revision and its picture or video.',
  service: 'Anyone with this link can open the selected recording and words. Separate intros and closings are left out.',
}

async function copy(text: string): Promise<boolean> {
  try { await navigator.clipboard.writeText(text); return true } catch { return false }
}

/** "Opened 3 times, last Tue 2:14 PM" or "Not opened yet". */
function opened(l: ShareLink, tz: string) {
  if (!l.opens || !l.last_opened_at) return 'Not opened yet'
  const last = `${dateShort(l.last_opened_at, tz)}, ${timeOf(l.last_opened_at, tz)}`
  return l.opens === 1 ? `Opened once, ${last}` : `Opened ${l.opens} times, last ${last}`
}

function until(l: ShareLink, tz: string) {
  if (l.state === 'off') return `Turned off ${l.revoked_at ? dateShort(l.revoked_at, tz) : ''}`
  if (l.state === 'expired') return `Ended ${dateShort(l.expires_at, tz)}`
  return `Works until ${dateLong(l.expires_at, tz)}`
}

/** The Share button for a file, a post or a service; opens the share sheet. */
export function ShareButton({ target, title, label = 'Share', primary = false }: { target: ShareTarget; title: string; label?: string; primary?: boolean }) {
  const { me } = useStore()
  const [open, setOpen] = useState(false)
  if (!can(me, 'library.write')) return null
  return (
    <>
      <button type="button" className={`btn${primary ? ' primary' : ''}`} onClick={() => setOpen(true)}><Icon name="share" size={18} />{label}</button>
      {open && <ShareSheet target={target} title={title} onClose={() => setOpen(false)} />}
    </>
  )
}

const modes = { latest_approved: 'Latest approved', scheduled: 'Scheduled to air', locked: 'Locked revision' }
function ModePicker({ mode, change }: { mode: ShareMode; change: (m: ShareMode) => void }) {
  return <Field label="What viewers see">
    <select className="select" value={mode} onChange={e => change(e.target.value as ShareMode)}>
      {Object.entries(modes).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
    </select>
    <small className="muted">{mode === 'latest_approved' ? 'Updates after each approval. Drafts stay private.'
      : mode === 'scheduled' ? 'Follows the next scheduled revision. Unavailable when nothing is scheduled.'
      : 'Stays on one revision through future approvals.'}</small>
  </Field>
}

export function ShareSheet({ target, title, onClose }: { target: ShareTarget; title: string; onClose: () => void }) {
  const { me, content } = useStore()
  const [item] = useState(() => target.kind === 'media' ? undefined : content.find((x) => x.id === target.content_id))
  const [rev, setRev] = useState(item?.latest_approved_rev ?? item?.latest_rev)
  const initial = item && !item.latest_approved_rev ? 'locked' : 'latest_approved'
  const [mode, setMode] = useState<ShareMode>(initial)
  const [extras, setExtras] = useState(false)
  const selected = item?.revisions.find((r) => r.rev === rev)
  const tz = me.org.timezone
  const toast = useToast()
  const q = target.kind === 'media' ? { kind: 'media', media_id: target.media_id } : { kind: target.kind, content_id: target.content_id }
  const links = useLoad(() => api.shares(q))
  const active = (links.data ?? []).filter((l) => l.state === 'active')
  const [making, setMaking] = useState(false)
  const [days, setDays] = useState<number>(14)
  const [who, setWho] = useState('')
  const [dl, setDl] = useState(false)
  const [fresh, setFresh] = useState<number | null>(null)
  const { busy, run } = useDo()
  const showForm = making || (links.data !== null && active.length === 0)
  return (
    <Sheet title={target.kind === 'service' ? 'Share a service preview' : 'Share'} eyebrow={title} onClose={onClose}>
      <p className="muted" style={{ margin: 0 }}>{WHAT[target.kind]} It stops working on the day you choose, or when you turn it off.</p>
      {links.data === null ? <Skeleton rows={1} /> : active.map((l) => (
        <LinkCard key={l.id} l={l} tz={tz} fresh={fresh === l.id} onChanged={links.reload} />
      ))}
      {showForm ? (
        <form className="card pad stack" onSubmit={async (e) => {
          e.preventDefault()
          const made = await run(() => api.makeShare({ ...target, days, label: who.trim(), allow_download: dl, mode: target.kind === 'media' ? undefined : mode, rev: mode === 'locked' ? rev : undefined, include_extras: extras && mode === 'locked' }))
          if (!made) return
          setFresh(made.id); setMaking(false); setWho(''); setDl(false); setExtras(false); setMode(initial); setRev(item?.latest_approved_rev ?? item?.latest_rev)
          await links.reload()
          if (made.url && await copy(made.url)) toast('Link made and copied')
          else toast('Link made')
        }}>
          {target.kind !== 'media' && <ModePicker mode={mode} change={setMode} />}
          {mode === 'locked' && item && selected && <>
            <Field label="Version to share"><select className="select" value={rev} onChange={e => setRev(Number(e.target.value))}>
              {item.revisions.filter(r => r.approved || r.rev === item.latest_rev).map(r =>
                <option key={r.rev} value={r.rev}>Revision {r.rev} · {r.approved ? 'Approved' : 'Draft for review'}</option>)}
            </select></Field>
            <span className="muted">{selected.title || item.title}</span>
            {!selected.approved && <Notice tone="warn">Anyone with this link can open the draft without signing in.</Notice>}
          </>}
          {mode === 'locked' && target.kind === 'service' && <label className="check"><input type="checkbox" checked={extras} onChange={(e) => setExtras(e.target.checked)} />Include the current transcript, clips and posts for the week, including drafts</label>}
          <Field label="Who is it for? (optional, only your team sees this)">
            <input className="input" value={who} onChange={(e) => setWho(e.target.value)} maxLength={120} placeholder="For example, Bishop Curtis" aria-label="Who is it for" />
          </Field>
          <div className="field">
            <span id="share-days">Works for</span>
            <div><div className="seg" role="group" aria-labelledby="share-days">
              {DAYS.map((d) => <button type="button" key={d} aria-pressed={days === d} onClick={() => setDays(d)}>{d} days</button>)}
            </div></div>
          </div>
          <label className="check"><input type="checkbox" checked={dl} onChange={(e) => setDl(e.target.checked)} />Let them download the files</label>
          <div className="cluster">
            <button className="btn primary" disabled={busy}><Icon name="link" size={18} />Make the link</button>
            {active.length > 0 && <button type="button" className="btn" onClick={() => setMaking(false)}>Cancel</button>}
          </div>
        </form>
      ) : <div><button type="button" className="btn" onClick={() => setMaking(true)}><Icon name="link" size={18} />Make another link</button></div>}
      <p className="faint" style={{ margin: 0 }}>Anyone who has a link can open it, so send it only to the people it is for. Every link is listed in Settings › Shared links.</p>
    </Sheet>
  )
}

function LinkCard({ l, tz, fresh, onChanged, showWhat = false }: { l: ShareLink; tz: string; fresh?: boolean; onChanged: () => unknown; showWhat?: boolean }) {
  const toast = useToast()
  const { busy, run } = useDo()
  const [confirm, setConfirm] = useState(false)
  const [editing, edit] = useState(false)
  const [mode, change] = useState<ShareMode>('latest_approved')
  const { content } = useStore()
  const item = content.find(c => c.id === l.content_id)
  const [rev, select] = useState<number | undefined>()
  const live = l.state === 'active'
  const native = typeof navigator !== 'undefined' && 'share' in navigator
  return (
    <div className={`card pad stack-s share-card${fresh ? ' fresh' : ''}`}>
      <div className="spread">
        <span className="row-title">{showWhat ? l.what : (l.label || `Link made ${dateShort(l.created_at, tz)}`)}</span>
        <Pill tone={live ? (l.opens ? 'ok' : '') : 'warn'}>{live ? (l.opens ? 'Opened' : 'Not opened yet') : l.state === 'off' ? 'Turned off' : 'Expired'}</Pill>
      </div>
      {l.kind !== 'media' && <strong>{modes[l.mode]}</strong>}
      {l.rev && <span className="faint">Revision {l.rev} · {l.draft ? 'Shared as a draft' : 'Approved'}{l.include_extras ? ' · Includes related material' : ''}</span>}
      {live && l.available === false && <Notice tone="warn">Check the schedule, files and restrictions. This preview is unavailable.</Notice>}
      {showWhat && l.label && <span className="faint">For {l.label}</span>}
      <span className="faint">{l.opens ? `${opened(l, tz)} · ` : ''}{until(l, tz)}{l.allow_download ? ' · Downloads allowed' : ''}{l.created_by ? ` · Made by ${l.created_by}` : ''}</span>
      {live && l.kind !== 'media' && (editing ? <div className="stack-s">
        <ModePicker mode={mode} change={change} />
        {mode === 'locked' && <Field label="Lock to"><select className="select" value={rev ?? ''} onChange={e => select(Number(e.target.value) || undefined)}>
          <option value="">Latest approval when saved</option>
          {item?.revisions.filter(r => r.approved).map(r => <option key={r.rev} value={r.rev}>Revision {r.rev}</option>)}
        </select></Field>}
        <small>Everyone with this URL will see the updated preview. The expiry and download settings stay the same.{l.include_extras && ' Related material will be removed.'}</small>
        <div className="cluster">
          <button type="button" className="btn primary sm" disabled={busy} onClick={async () => {
            if (await run(() => api.changeShare(l.id, { mode, rev: mode === 'locked' ? rev : undefined }), 'Updated at the same URL')) {
              edit(false)
              await onChanged()
            }
          }}>Save changes</button>
          <button type="button" className="btn sm" onClick={() => edit(false)}>Cancel</button>
        </div>
      </div> : <div><button type="button" className="btn sm" onClick={() => { change('latest_approved'); select(undefined); edit(true) }}>Update existing link</button></div>)}
      {live && l.url && <input className="input share-url" readOnly value={l.url} aria-label="Link" onFocus={(e) => e.currentTarget.select()} />}
      {live && (
        <div className="cluster">
          {l.url && <button type="button" className="btn sm primary" onClick={async () => toast(await copy(l.url!) ? 'Link copied' : 'Select the link above and copy it', )}><Icon name="copy" size={16} />Copy link</button>}
          {l.url && native && <button type="button" className="btn sm" onClick={() => { navigator.share({ title: l.what, url: l.url! }).catch(() => {}) }}><Icon name="send" size={16} />Send…</button>}
          {l.url && <a className="btn sm" href={l.url} target="_blank" rel="noopener noreferrer"><Icon name="eye" size={16} />Open</a>}
          <button type="button" className="btn sm" disabled={busy} onClick={async () => { if (await run(() => api.changeShare(l.id, { days: 14 }), 'It works for 14 more days')) await onChanged() }}><Icon name="clock" size={16} />14 more days</button>
          {confirm
            ? <><button type="button" className="btn sm danger" disabled={busy} onClick={async () => { if (await run(() => api.turnOffShare(l.id), 'Link turned off')) await onChanged() }}>Yes, turn off</button>
                <button type="button" className="btn sm" onClick={() => setConfirm(false)}>Keep</button></>
            : <button type="button" className="btn sm quiet danger" onClick={() => setConfirm(true)}>Turn off</button>}
        </div>
      )}
    </div>
  )
}

/** Settings › Shared links: every link the team made, newest first. */
export function SharesScreen() {
  const { me } = useStore()
  const tz = me.org.timezone
  const links = useLoad(() => api.shares())
  const [ended, setEnded] = useState(false)
  const on = (links.data ?? []).filter((l) => l.state === 'active')
  const done = (links.data ?? []).filter((l) => l.state !== 'active')
  return (
    <>
      <PageHead title="Shared links" lede="Private links that let someone watch, listen or read without signing in. Make one with Share on a file, a post or a service." />
      {links.data === null ? <Skeleton rows={2} /> : links.data.length === 0 ? (
        <Empty icon="share" title="Nothing is shared">Open a recording in Studio, or a service in Posts, and tap Share. The link and whether it was opened show here.</Empty>
      ) : (
        <>
          <section className="stack">
            <div className="h-sec"><h2>Working now</h2><span className="count">{on.length}</span></div>
            {on.length === 0 ? <p className="muted">No link works right now.</p> : on.map((l) => <LinkCard key={l.id} l={l} tz={tz} onChanged={links.reload} showWhat />)}
          </section>
          {done.length > 0 && (
            <section className="stack">
              <div className="h-sec"><h2>Ended</h2><button className="link-btn" onClick={() => setEnded(!ended)}>{ended ? 'Hide' : `Show ${done.length}`}</button></div>
              {ended && <div className="list">{done.map((l) => (
                <div className="row" key={l.id}>
                  <Glyph name="link" />
                  <span className="row-main"><span className="row-title">{l.what}</span><span className="faint">{l.label ? `For ${l.label} · ` : ''}{opened(l, tz)} · {until(l, tz)}</span></span>
                </div>
              ))}</div>}
            </section>
          )}
        </>
      )}
    </>
  )
}
