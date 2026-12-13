import { useState } from 'react'
import { call } from '../api'
import { useStore, type Tab } from '../store'
import { dateShort, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, timeOf, useDo, useLoad, type IconName } from '../ui'

type Check = { label: string; detail: string; ok: boolean; route: Tab }
type Drill = { at?: string; database?: boolean; key?: boolean; media?: boolean; entries?: number; title?: string; reason?: string }
type Plan = { name: string; mode: string; seats: number; library_bytes: number; team_seats: number; team_bytes: number; customer: boolean; status: string | null; until: number | null }
type Installation = {
  environment: string; clock: boolean; isolated: boolean; checks: Check[]; drill: Drill; plan: Plan
  usage: { people: number; used: number; reserved: number }
  workers: { key: string; label: string; last_at: string | null; state: string }[]
}
const format = (bytes: number) => bytes === 0 ? '0 MB' : bytes < 1024**3 ? Math.ceil(bytes/1024**2) + ' MB' : (bytes/1024**3).toFixed(1) + ' GB'
const path = '/api/installation'

function Meter({ label, icon, used, cap, unit }: { label: string; icon: IconName; used: number; cap: number; unit: (v: number) => string }) {
  return <div className="stack-s"><div className="spread">
    <span className="cluster"><Icon name={icon} size={18} />{label}</span>
    <strong className="num">{unit(used)}{cap ? ' / ' + unit(cap) : ''}</strong></div>
    {cap > 0 && <progress max={cap} value={used} aria-label={label} />}
    {cap > 0 && used >= cap && <small className="faint">At limit · Existing services continue.</small>}
  </div>
}

function Billing({ plan, active }: { plan: Plan; active: boolean }) {
  const [confirm, setConfirm] = useState(false)
  const [consent, setConsent] = useState(false)
  const { run, busy } = useDo()
  const open = async (where: 'checkout' | 'portal') => {
    const r = await run(() => call<{ url: string }>('POST', '/api/billing/' + where))
    if (r) window.location.assign(r.url)
  }
  return <div className="stack-s">
    {plan.mode === 'off' ? <p className="muted">Online billing is off. The installation settings control access and allowances.</p> : !active ?
      <Notice tone="warn">Billing needs one dedicated installation.</Notice> : <>
        <p className="muted">{plan.mode === 'test' ? 'Stripe test mode · Use test details only.' : 'Stripe billing'} {plan.status && ' · ' + plan.status.replace(/_/g,' ')}</p>
        <div className="cluster">{(!plan.status || ['canceled','incomplete_expired'].includes(plan.status)) &&
          <button className="btn" onClick={() => setConfirm(true)}>Review Team plan</button>}
          {plan.customer && <button className="btn" disabled={busy} onClick={() => void open('portal')}>Manage billing</button>}
        </div>
        {confirm && <Sheet title="Team subscription" onClose={() => {setConfirm(false); setConsent(false)}}>
          <div className="stack">
            <p>{plan.team_seats ? plan.team_seats + ' active seats' : 'No seat cap'} · {plan.team_bytes ? format(plan.team_bytes) + ' in the library' : 'No extra library cap'}</p>
            <Notice tone="warn">{plan.mode === 'test' ? 'Test checkout. No real payment.' : 'Paid subscription. Check the price, currency and renewal period on the Stripe checkout page before paying.'}</Notice>
            <label className="check"><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />Continue to Stripe to review the subscription.</label>
            <button className="btn primary" disabled={!consent || busy} onClick={() => void open('checkout')}>Open Stripe Checkout</button>
          </div>
        </Sheet>}
      </>}
  </div>
}

export function InstallationScreen() {
  const { go, me } = useStore()
  const { data, reload, error } = useLoad(() => call<Installation>('GET', path))
  const { run, busy } = useDo()
  const [open, setOpen] = useState<'drill'|'export'|null>(null)
  const [read, setRead] = useState(false)
  const verify = async () => {
    const result = await run(() => call<Drill>('POST', path + '/rehearse'))
    if (result) { setOpen(null); await reload() }
  }
  if (error) return <Notice tone="warn">{error} <button className="btn sm" onClick={reload}>Try again</button></Notice>
  if (!data) return <Skeleton />
  const { drill, usage, plan, checks } = data
  const passed = checks.filter(c => c.ok).length
  const tz = me.org.timezone
  return <>
    <PageHead title="Church operations" eyebrow={me.org.name + ' · Owner'}>
      <button className="btn" onClick={reload}>Refresh</button>
    </PageHead>
    <div className="cluster"><Pill>{data.environment}</Pill><Pill tone={data.isolated ? 'ok' : 'warn'}>{data.isolated ? 'Dedicated database' : 'Shared database'}</Pill>
      <Pill tone={data.clock ? 'ok' : ''}>{data.clock ? 'Publishing clock enabled' : 'Publishing clock off'}</Pill>
    </div>
    <div className="studio-columns">
      <section className="stack">
        <div className="card stack checkup">
          <div className="spread"><h3>Getting ready</h3><b className="num">{passed} of {checks.length}</b></div>
          <progress aria-label="Readiness checks" value={passed} max={checks.length} />
          {checks.map(c => <button className="row" key={c.label} onClick={() => c.route === 'pilot' ? setOpen('drill') : go(c.route)}>
            <span className={'check-marker' + (c.ok ? ' done' : '')}><Icon name={c.ok ? 'check' : 'clock'} size={19} /></span>
            <span className="row-main"><strong>{c.label}</strong><span className="muted">{c.detail}</span></span>
            <Icon name="chevron" size={17} />
          </button>)}
          <p className="faint">This checklist never activates a channel. Review the preflight for each service.</p>
        </div>
      </section>
      <section className="stack">
        <div className="card stack"><div className="spread"><h3>Plan & capacity</h3><Pill>{plan.name}</Pill></div>
          <Meter label="Active seats" icon="people" used={usage.people} cap={plan.seats} unit={String} />
          <Meter label="Library" icon="library" used={usage.used+usage.reserved} cap={plan.library_bytes} unit={format} />
          <span className="faint">Includes {format(usage.reserved)} reserved for unfinished uploads and any library files on external storage.</span>
          <Billing plan={plan} active={data.isolated} />
        </div>
        <div className="card stack">
          <div className="spread"><h3>Recovery</h3><Icon name="shield" /></div>
          {drill.at ? <div className="stack-s">
            <Pill tone={drill.media ? 'ok' : 'warn'}>{drill.media ? 'Verified playback' : 'Check recording'}</Pill>
            <span className="faint">{dateShort(drill.at,tz)} · {timeOf(drill.at,tz)}</span>
            <span>Database and key verified · {drill.entries} calendar entries</span>
            <span className="muted">{drill.media ? 'Copied, checksum verified and played · ' + drill.title : drill.reason}</span>
          </div> : <p className="muted">Check a disposable copy of the database, its key and one local recording. Live data stays in place.</p>}
          <div className="cluster"><button className="btn primary" disabled={!data.isolated} onClick={() => setOpen('drill')}>Rehearse restore</button>
            <button className="btn" onClick={() => go('health',{ sub:'backups' })}>Backups</button>
          </div>
        </div>
        <div className="card stack-s">
          <h3>Editorial export</h3>
          <p className="muted">Take your service dates, posts, revision history, approvals, receipts and file inventory with you.</p>
          <div><button className="btn" onClick={() => { setRead(false); setOpen('export') }}>Export church data</button></div>
        </div>
      </section>
    </div>
    <Section title="Worker activity">
      <div className="list">{data.workers.map(w => <button className="row" key={w.key} onClick={() => go('addons')}>
        <GlyphWorker /><span className="row-main"><strong>{w.label}</strong>
          <span className="muted">{w.last_at ? 'Last contact · ' + dateShort(w.last_at,tz) + ', ' + timeOf(w.last_at,tz) : 'No contact yet'}</span></span>
        <Pill tone={w.state === 'broken' ? 'warn' : w.state === 'ok' ? 'ok' : ''}>{w.state}</Pill><Icon name="chevron" size={17} />
      </button>)}</div>
    </Section>
    {open === 'drill' && <Sheet title="Check a restored copy" onClose={() => !busy && setOpen(null)}>
      <div className="stack"><p>urPost will make and restore a new temporary snapshot, verify the database and key, then copy and decode a sample recording up to 512 MB.</p>
        <p className="muted">No channel is contacted. The copy is removed afterward. Keep separate backups of your media and key for an actual recovery.</p>
        <button className="btn primary" disabled={!data.isolated || busy} onClick={() => void verify()}>{busy ? 'Checking the copy…' : 'Run restore check'}</button>
      </div>
    </Sheet>}
    {open === 'export' && <Sheet title="Download editorial data" onClose={() => setOpen(null)}>
      <div className="stack"><p>Includes team drafts and published material in JSON. Media files, private notes, people, credentials and system settings are excluded. Use Backups for disaster recovery.</p>
        <label className="check"><input type="checkbox" checked={read} onChange={e => setRead(e.target.checked)} />I’ll store this export privately.</label>
        {read && <a className="btn primary" href={path + '/export'} download>Download JSON</a>}
      </div>
    </Sheet>}
  </>
}

function GlyphWorker() {
  return <span className="tile-icon"><Icon name="plug" size={20} /></span>
}
