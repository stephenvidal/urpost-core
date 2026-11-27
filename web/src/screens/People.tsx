import { useState } from 'react'
import { api, ROLES, ROLE_INFO, roleLabel, type Person } from '../api'
import { useStore } from '../store'
import { Avatar, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, dateShort, useDo, useLoad, useToast } from '../ui'

export function PeopleScreen() {
  const { me } = useStore()
  const people = useLoad(() => api.people())
  const invites = useLoad(() => api.invites())
  const [adding, setAdding] = useState(false)
  const [sel, setSel] = useState<Person | null>(null)
  const { busy, run } = useDo()
  const roles = me.role === 'owner' ? ROLES : ROLES.filter((r) => r !== 'owner')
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
                  <span className="faint">{roleLabel(i.role)} · link works until {dateShort(i.expires_at, me.org.timezone)}{i.name ? ` · ${i.email}` : ''}</span></span>
                <button className="btn sm quiet danger" disabled={busy} onClick={() => void run(async () => { await api.revokeInvite(i.id); await invites.reload() }, 'Invite cancelled')}>Cancel</button>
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
      {adding && <InviteSheet roles={roles} onClose={() => setAdding(false)} onDone={async () => { await people.reload(); await invites.reload() }} />}
    </>
  )
}

/** Invite someone: a one-time link they open to choose their own password. Setting a password for them is still
 *  possible, for a person who can't receive a link. */
function InviteSheet({ roles, onClose, onDone }: { roles: string[]; onClose: () => void; onDone: () => Promise<void> }) {
  const [f, setF] = useState({ email: '', name: '', password: '', role: 'producer' })
  const [direct, setDirect] = useState(false)
  const [link, setLink] = useState('')
  const { busy, run } = useDo()
  const toast = useToast()
  const copy = async () => { try { await navigator.clipboard.writeText(link); toast('Link copied') } catch { toast('Select the link and copy it', 'bad') } }
  if (link) return (
    <Sheet title="Send this link" eyebrow="Invite" onClose={onClose}>
      <Notice tone="ok">Invite made for {f.name || f.email}. The link works once, for 7 days, and is shown only now.</Notice>
      <div className="copy-box"><code>{link}</code><button className="btn sm" onClick={() => void copy()}><Icon name="copy" size={16} />Copy</button></div>
      <p className="muted">Send it by text or email. When they open it they choose their own password and land on Home with a short list of what to set up.</p>
      <div className="cluster">
        <a className="btn" href={`mailto:${encodeURIComponent(f.email)}?subject=${encodeURIComponent('Join our team on urPost')}&body=${encodeURIComponent(`You're invited to help with our services on urPost. Open this link to choose your password:\n\n${link}\n\nThe link works once, for 7 days.`)}`}><Icon name="mail" size={16} />Open in email</a>
        <button className="btn primary" onClick={onClose}>Done</button>
      </div>
    </Sheet>
  )
  return (
    <Sheet title="Invite someone" eyebrow="Team" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => {
        e.preventDefault()
        if (direct) {
          if (await run(() => api.addPerson(f), `${f.name || f.email} added`)) { await onDone(); onClose() }
          return
        }
        const inv = await run(() => api.invite({ email: f.email, name: f.name, role: f.role }))
        if (inv?.path) { setLink(inv.url || `${window.location.origin}${inv.path}`); await onDone() }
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
        <label className="check"><input type="checkbox" checked={direct} onChange={(e) => setDirect(e.target.checked)} />Set a password for them instead of sending a link</label>
        {direct && <Field label="Starting password, 10 or more characters"><input className="input" type="password" minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" required /></Field>}
        <button className="btn primary block" disabled={busy}>{direct ? 'Add to the team' : 'Make invite link'}</button>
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
