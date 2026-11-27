import { useState } from 'react'
import { api, ROLES, ROLE_INFO, roleLabel, type Invite, type Person } from '../api'

type MailStatus = { ready: boolean; why: string; sender: string }
import { useStore } from '../store'
import { Avatar, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, dateShort, useDo, useLoad, useToast } from '../ui'

export function PeopleScreen() {
  const { me } = useStore()
  const people = useLoad(() => api.people())
  const invites = useLoad(() => api.invites())
  const mail = useLoad(() => api.inviteMail())
  const [adding, setAdding] = useState(false)
  const [sel, setSel] = useState<Person | null>(null)
  const { busy, run } = useDo()
  const roles = me.role === 'owner' ? ROLES : ROLES.filter((r) => r !== 'owner')
  const toast = useToast()
  /** A fresh link replaces the old one (only its hash was kept, so the old link can't be re-sent as it was). */
  const resend = async (i: Invite) => {
    const inv = await run(() => api.invite({ email: i.email, name: i.name, role: i.role, send_email: true }))
    if (!inv) return
    await invites.reload()
    toast(inv.emailed === 'sent' ? `New link emailed to ${i.email}` : `The email didn't go: ${(inv.emailed ?? '').replace(/^(failed|not set up):\s*/, '')}`, inv.emailed === 'sent' ? undefined : 'bad')
  }
  return (
    <>
      <PageHead title="Team" lede="Who can sign in, and what each person can do. New people join with an invite link and choose their own password.">
        <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Invite</button>
      </PageHead>
      {people.data === null ? <Skeleton rows={3} /> : people.data.length === 0 ? <Empty icon="people" title="No one yet" /> : (
        <div className="list">
          {people.data.map((p) => (
            <div className="row person" key={p.user_id}>
              <Avatar name={p.name || p.email} />
              <span className="row-main">
                <span className="row-title">{p.name || p.email}{p.email === me.email && <span className="faint"> (you)</span>}{!p.active && <> <Pill>Switched off</Pill></>}</span>
                <span className="faint clip">{p.email}</span>
              </span>
              <select className="select role-select" aria-label={`Role for ${p.email}`} value={p.role}
                disabled={busy || (p.role === 'owner' && me.role !== 'owner')}
                onChange={(e) => void run(async () => { await api.setRole(p.user_id, e.target.value); await people.reload() }, `${p.name || p.email} is now ${roleLabel(e.target.value)}`)}>
                {ROLES.map((r) => <option key={r} value={r} disabled={r === 'owner' && me.role !== 'owner'}>{roleLabel(r)}</option>)}
              </select>
              <button className="icon-btn" aria-label={`Manage ${p.name || p.email}`} onClick={() => setSel(p)}><Icon name="edit" size={18} /></button>
            </div>
          ))}
        </div>
      )}
      {invites.data && invites.data.length > 0 && (
        <Section title="Invited, not joined yet" count={invites.data.length}>
          <div className="list">
            {invites.data.map((i) => (
              <div className="row" key={i.id}>
                <Glyph name="mail" tone="gold" />
                <span className="row-main"><span className="row-title">{i.name || i.email}</span>
                  <span className="faint">{roleLabel(i.role)} · link works until {dateShort(i.expires_at, me.org.timezone)}{i.name ? ` · ${i.email}` : ''}</span>
                  <span className="cluster invite-acts">
                    {mail.data?.ready && <button className="btn sm" disabled={busy} onClick={() => void resend(i)}><Icon name="mail" size={16} />Send again</button>}
                    <button className="btn sm quiet danger" disabled={busy} onClick={() => void run(async () => { await api.revokeInvite(i.id); await invites.reload() }, 'Invite cancelled')}>Cancel</button>
                  </span></span>
              </div>
            ))}
          </div>
        </Section>
      )}
      <Section title="What each role can do">
        <div className="list">
          {ROLES.filter((r) => r !== 'monitor').map((r) => (
            <div className="row compact" key={r}><span className="role-name">{roleLabel(r)}</span><span className="muted">{ROLE_INFO[r].does}</span></div>
          ))}
        </div>
      </Section>
      {sel && <PersonSheet p={sel} self={sel.email === me.email} canOwner={me.role === 'owner'} onClose={() => setSel(null)} onChanged={async () => { await people.reload() }} />}
      {adding && <InviteSheet roles={roles} mail={mail.data} onClose={() => setAdding(false)} onDone={async () => { await people.reload(); await invites.reload() }} />}
    </>
  )
}

/** Invite someone: a one-time link they open to choose their own password, emailed to them through the mail login
 *  saved in Alerts › Email (and always shown here to copy). Setting a password for them is still possible, for a
 *  person who can't receive a link. */
function InviteSheet({ roles, mail, onClose, onDone }: { roles: string[]; mail: MailStatus | null; onClose: () => void; onDone: () => Promise<void> }) {
  const { go } = useStore()
  const [f, setF] = useState({ email: '', name: '', password: '', role: 'producer' })
  const [direct, setDirect] = useState(false)
  const [send, setSend] = useState(true)
  const [made, setMade] = useState<{ link: string; emailed: string } | null>(null)
  const { busy, run } = useDo()
  const toast = useToast()
  const emailing = !!mail?.ready && send
  const who = f.name || f.email
  const copy = async () => { try { await navigator.clipboard.writeText(made?.link ?? ''); toast('Link copied') } catch { toast('Select the link and copy it', 'bad') } }
  if (made) {
    const sent = made.emailed === 'sent'
    const failed = made.emailed.startsWith('failed')
    return (
      <Sheet title={sent ? 'Invite sent' : 'Send this link'} eyebrow="Invite" onClose={onClose}>
        {sent ? <Notice tone="ok">Emailed to {f.email}. When they open it, they choose their own password and land on Home with a short list of what to set up.</Notice>
          : failed ? <Notice tone="warn">The invite is made, but the email didn't go: {made.emailed.replace(/^failed:\s*/, '')}. Copy the link below and send it yourself.</Notice>
            : <Notice tone="ok">Invite made for {who}. The link works once, for 7 days, and is shown only now.</Notice>}
        <div className="stack-s">
          {sent && <p className="eyebrow">The link, if they need it again</p>}
          <div className="copy-box"><code>{made.link}</code><button className="btn sm" onClick={() => void copy()}><Icon name="copy" size={16} />Copy</button></div>
        </div>
        {!sent && <p className="muted">Send it by text or email. The link works once, for 7 days.</p>}
        <div className="cluster">
          {!sent && <a className="btn" href={`mailto:${encodeURIComponent(f.email)}?subject=${encodeURIComponent('Join our team on urPost')}&body=${encodeURIComponent(`You're invited to help with our services on urPost. Open this link to choose your password:\n\n${made.link}\n\nThe link works once, for 7 days.`)}`}><Icon name="mail" size={16} />Open in email</a>}
          <button className="btn primary" onClick={onClose}>Done</button>
        </div>
      </Sheet>
    )
  }
  return (
    <Sheet title="Invite someone" eyebrow="Team" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        if (direct) {
          const p = await run(() => api.addPerson({ ...f, send_email: emailing }))
          if (!p) return
          if (!emailing || p.emailed === 'sent') toast(emailing ? `${who} added and emailed where to sign in` : `${who} added`)
          else toast(`${who} added, but the email didn't go. Tell them where to sign in.`, 'bad')
          await onDone(); onClose()
          return
        }
        const inv = await run(() => api.invite({ email: f.email, name: f.name, role: f.role, send_email: emailing }))
        if (inv?.path) { setMade({ link: inv.url || `${window.location.origin}${inv.path}`, emailed: inv.emailed ?? '' }); await onDone() }
      }}>
        <Field label="Email"><input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoComplete="off" required autoFocus /></Field>
        <Field label="Name (optional)"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoComplete="off" /></Field>
        <fieldset className="role-pick">
          <legend>Role</legend>
          {roles.filter((r) => r !== 'monitor').map((r) => (
            <label key={r} className="role-opt">
              <input type="radio" name="role" value={r} checked={f.role === r} onChange={() => setF({ ...f, role: r })} />
              <span className="row-main"><span className="row-title">{roleLabel(r)}</span><span className="faint">{ROLE_INFO[r].does}</span></span>
            </label>
          ))}
        </fieldset>
        {mail?.ready
          ? <label className="check"><input type="checkbox" checked={send} onChange={(e) => setSend(e.target.checked)} /><span className="check-text"><span>{direct ? 'Email them where to sign in (never the password)' : 'Email the invite to them'}</span><span className="faint">From {mail.sender}</span></span></label>
          : mail && (
            <Notice tone="">
              <span className="stack-s"><span>Invites can't be emailed yet. {mail.why} You'll get a link to copy and send.</span>
                <span><button type="button" className="btn sm" onClick={() => { onClose(); go('alerts') }}><Icon name="mail" size={16} />Set up email</button></span></span>
            </Notice>
          )}
        <label className="check"><input type="checkbox" checked={direct} onChange={(e) => setDirect(e.target.checked)} />Set a password for them instead of sending a link</label>
        {direct && <Field label="Starting password, 10 or more characters"><input className="input" type="password" minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" required /></Field>}
        <button className="btn primary block" disabled={busy}>{direct ? 'Add to the team' : emailing ? 'Send invite' : 'Make invite link'}</button>
      </form>
    </Sheet>
  )
}

/** One person: change their name, or take them off the team. Their account and history stay. */
function PersonSheet({ p, self, canOwner, onClose, onChanged }: { p: Person; self: boolean; canOwner: boolean; onClose: () => void; onChanged: () => Promise<void> }) {
  const [name, setName] = useState(p.name)
  const [confirm, setConfirm] = useState(false)
  const { busy, run } = useDo()
  const locked = p.role === 'owner' && !canOwner
  return (
    <Sheet title={p.name || p.email} eyebrow={roleLabel(p.role)} onClose={onClose}>
      <p className="muted">{p.email}</p>
      <form className="stack-s" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.editPerson(p.user_id, { name: name.trim() }), 'Name saved')) await onChanged() }}>
        <Field label="Name">
          <span className="cluster">
            <input className="input" value={name} onChange={(e) => setName(e.target.value)} disabled={locked} maxLength={200} style={{ flex: 1, minWidth: 0 }} />
            <button className="btn" disabled={busy || locked || name.trim() === p.name}>Save</button>
          </span>
        </Field>
      </form>
      <div className="stack-s">
        <p className="eyebrow">Access</p>
        {self ? <p className="muted">You can't switch yourself off.</p>
          : locked ? <p className="muted">Only an owner can switch an owner off.</p>
          : (
            <>
              <p className="muted">{p.active ? 'Switching off signs them out now and refuses their sign-in, including read-only access. Nothing they made is touched.' : 'Switched off: they cannot sign in.'}{p.role === 'monitor' && ' A monitor can only read jobs, add-ons and the activity log.'}</p>
              <div><button className={p.active ? 'btn' : 'btn primary'} disabled={busy} onClick={async () => { if (await run(() => api.editPerson(p.user_id, { active: !p.active }), p.active ? 'Switched off' : 'Switched on')) { await onChanged(); onClose() } }}>{p.active ? 'Switch off' : 'Switch on'}</button></div>
            </>
          )}
      </div>
      <div className="danger-zone stack-s">
        <p className="eyebrow">Remove</p>
        {self ? <p className="muted">You can't remove yourself. Another owner or admin can.</p>
          : locked ? <p className="muted">Only an owner can remove an owner.</p>
          : confirm ? (
            <>
              <Notice tone="warn">{p.name || p.email} is signed out of this organization straight away. Everything they wrote, approved or sent stays, with their name on it.</Notice>
              <div className="cluster">
                <button className="btn danger" disabled={busy} onClick={async () => { if (await run(() => api.removePerson(p.user_id), 'Removed from the team')) { await onChanged(); onClose() } }}>Yes, remove them</button>
                <button className="btn" onClick={() => setConfirm(false)}>Keep</button>
              </div>
            </>
          ) : (
            <>
              <p className="muted">Takes them off the team. You can add them again later.</p>
              <div><button className="btn danger" onClick={() => setConfirm(true)}><Icon name="x" size={18} />Remove from the team</button></div>
            </>
          )}
      </div>
    </Sheet>
  )
}
