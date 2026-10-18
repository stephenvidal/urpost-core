import { useState } from 'react'
import { api, ROLES } from '../api'
import { useStore } from '../store'
import { Avatar, Empty, Field, Icon, PageHead, Sheet, Skeleton, useDo, useLoad } from '../ui'

export function PeopleScreen() {
  const { me } = useStore()
  const people = useLoad(() => api.people())
  const [adding, setAdding] = useState(false)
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
              <span className="row-main"><span className="row-title">{p.name || p.email}</span><span className="muted clip">{p.email}</span></span>
              <select className="select" style={{ width: 142, minHeight: 40 }} aria-label={`Role for ${p.email}`} value={p.role}
                disabled={p.role === 'owner' && me.role !== 'owner'}
                onChange={(e) => void run(async () => { await api.setRole(p.user_id, e.target.value); await people.reload() }, 'Role changed')}>
                {ROLES.map((r) => <option key={r}>{r}</option>)}
              </select>
            </div>
          ))}
        </div>
      )}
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
