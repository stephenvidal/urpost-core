import { useState } from 'react'
import { api, ROLES, type Person } from '../api'
import { useStore } from '../store'
import { Avatar, Empty, Field, Icon, Notice, PageHead, Sheet, Skeleton, useDo, useLoad } from '../ui'

export function PeopleScreen() {
  const { me } = useStore()
  const people = useLoad(() => api.people())
  const [adding, setAdding] = useState(false)
  const [sel, setSel] = useState<Person | null>(null)
  const { run } = useDo()
  const roles = me.role === 'owner' ? ROLES : ROLES.filter((r) => r !== 'owner')
  return (
    <>
      <PageHead eyebrow="People" title="Who's on the team">
        <button className="btn primary" onClick={() => setAdding(true)}><Icon name="plus" size={18} />Add</button>
      </PageHead>
      {people.data === null ? <Skeleton rows={3} /> : people.data.length === 0 ? <Empty icon="people" title="No one yet" /> : (
        <div className="list">
          {people.data.map((p) => (
            <div className="row" key={p.user_id}>
              <Avatar name={p.name || p.email} />
              <span className="row-main"><span className="row-title">{p.name || p.email}{!p.active && <span className="pill" style={{ marginLeft: 8 }}>Off</span>}</span><span className="muted clip">{p.email}</span></span>
              <select className="select" style={{ width: 142, minHeight: 40 }} aria-label={`Role for ${p.email}`} value={p.role}
                disabled={p.role === 'owner' && me.role !== 'owner'}
                onChange={(e) => void run(async () => { await api.setRole(p.user_id, e.target.value); await people.reload() }, 'Role changed')}>
                {ROLES.map((r) => <option key={r}>{r}</option>)}
              </select>
              <button className="icon-btn" aria-label={`Manage ${p.name || p.email}`} onClick={() => setSel(p)}><Icon name="edit" size={18} /></button>
            </div>
          ))}
        </div>
      )}
      {sel && <PersonSheet p={sel} self={sel.email === me.email} canOwner={me.role === 'owner'} onClose={() => setSel(null)} onChanged={async () => { await people.reload() }} />}
      {adding && <AddSheet roles={roles} onClose={() => setAdding(false)} onAdded={async () => { await people.reload(); setAdding(false) }} />}
    </>
  )
}

function AddSheet({ roles, onClose, onAdded }: { roles: string[]; onClose: () => void; onAdded: () => void }) {
  const [f, setF] = useState({ email: '', name: '', password: '', role: 'contributor' })
  const { busy, run } = useDo()
  return (
    <Sheet title="Add a person" eyebrow="People" onClose={onClose}>
      <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => api.addPerson(f), 'Person added')) onAdded() }}>
        <Field label="Email"><input className="input" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
        <Field label="Name"><input className="input" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Starting password (10 or more characters)"><input className="input" type="password" minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" required /></Field>
        <Field label="Role"><select className="select" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>{roles.map((r) => <option key={r}>{r}</option>)}</select></Field>
        <button className="btn primary block" disabled={busy}>Add person</button>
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
    <Sheet title={p.name || p.email} eyebrow={p.role} onClose={onClose}>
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
