import { useCallback, useEffect, useState } from 'react'
import { api, ROLES, type Me, type Person } from '../api'
import { Card, Err, Field, useAction } from '../ui'

export function PeopleScreen({ me }: { me: Me }) {
  const [people, setPeople] = useState<Person[] | null>(null)
  const [f, setF] = useState({ email: '', name: '', password: '', role: 'contributor' })
  const { busy, error, run } = useAction()
  const load = useCallback(async () => setPeople(await api.people()), [])
  useEffect(() => { void run(load) }, [run, load])
  const roles = me.role === 'owner' ? ROLES : ROLES.filter((r) => r !== 'owner')
  return (
    <>
      <h1>People</h1>
      <Err text={error} />
      <Card title="Add a person">
        <form onSubmit={async (e) => {
          e.preventDefault()
          const ok = await run(async () => { await api.addPerson(f); await load(); return true })
          if (ok) setF({ email: '', name: '', password: '', role: 'contributor' })
        }}>
          <Field label="Email"><input type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} required /></Field>
          <Field label="Name"><input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Starting password (10 or more characters)">
            <input type="password" minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete="new-password" required /></Field>
          <Field label="Role"><select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}>
            {roles.map((r) => <option key={r}>{r}</option>)}</select></Field>
          <button className="primary" disabled={busy}>Add</button>
        </form>
      </Card>
      <Card>
        {people?.map((p) => (
          <div className="item row" key={p.user_id} style={{ justifyContent: 'space-between' }}>
            <div><h3>{p.name || p.email}</h3><div className="muted">{p.email}</div></div>
            <select aria-label={`Role for ${p.email}`} value={p.role} style={{ width: 150 }}
              disabled={p.role === 'owner' && me.role !== 'owner'}
              onChange={(e) => void run(async () => { await api.setRole(p.user_id, e.target.value); await load() })}>
              {ROLES.map((r) => <option key={r}>{r}</option>)}</select>
          </div>))}
      </Card>
    </>
  )
}
