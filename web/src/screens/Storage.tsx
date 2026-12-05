import { useEffect, useState } from 'react'
import { api, can, type StorageHere, type StorageReport } from '../api'
import { useStore } from '../store'
import { dateShort, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Skeleton, useDo, useLoad } from '../ui'
import { amount } from './Limits'

const GB = 1024 ** 3
const size = (b: number) => amount(b, 'bytes')
const BOX = { width: 20, height: 20, marginTop: 2, accentColor: 'var(--brand)' } as const

const FOLDERS: [string, string][] = [
  ['media', 'Library files'], ['streambox', 'Streambox pushes'], ['backups', 'Nightly backups'],
  ['work', 'Work files'], ['fonts', 'Fonts'], ['database', 'Database'], ['other_data', 'Other'],
]

/** One bar split into coloured parts, with a legend underneath. */
function Split({ parts, total, label }: { parts: { label: string; bytes: number; tone: string }[]; total: number; label: string }) {
  return (
    <div className="stack-s">
      <span className="split" role="img" aria-label={label}>
        {parts.filter((p) => p.bytes > 0).map((p) => <span key={p.label} style={{ width: `${Math.max(0.6, (p.bytes / total) * 100)}%`, background: p.tone }} />)}
      </span>
      <div className="split-legend">
        {parts.map((p) => (
          <span key={p.label} className="split-key"><i style={{ background: p.tone }} />{p.label} <span className="num faint">{size(p.bytes)}</span></span>
        ))}
      </div>
    </div>
  )
}

function HereRow({ r, tz }: { r: StorageHere; tz: string }) {
  const when = r.moving ? 'Moving now' : r.ready ? 'Moves next' : r.keep ? 'Kept here' : r.moves_at && r.why.startsWith('It aired less') ? `Moves ${dateShort(r.moves_at, tz)}` : null
  return (
    <div className="row">
      <Glyph name={r.moving ? 'upload' : r.ready ? 'check' : r.keep ? 'key' : 'clock'} tone={r.ready || r.moving ? 'ok' : ''} />
      <span className="row-main">
        <span className="row-title">{r.title}</span>
        <span className="faint">
          <span className="num">{size(r.size)}</span>
          {r.made_from ? ' · edited copy' : ''}
          {r.aired_at ? ` · aired ${dateShort(r.aired_at, tz)}` : ''}
          {!r.ready && !r.moving ? ` · ${r.why}` : ''}
        </span>
      </span>
      {when && <Pill tone={r.ready || r.moving ? 'ok' : ''}>{when}</Pill>}
    </div>
  )
}

/** Settings › Storage: where recordings live, what fills the server disk, and the rules that keep it and R2 healthy. */
export function StorageScreen() {
  const { me, go } = useStore()
  const tz = me.org.timezone
  const s = useLoad(() => api.storage())
  const { busy, run } = useDo()
  const d: StorageReport | null | undefined = s.data
  const [days, setDays] = useState('')
  const [budget, setBudget] = useState('')
  const [whenFull, setWhenFull] = useState(true)
  useEffect(() => {
    if (!d) return
    setDays(String(d.rules.offload_days)); setBudget(String(d.rules.r2_budget_gb)); setWhenFull(d.rules.offload_when_full)
  }, [d])
  if (s.error) return <><PageHead title="Storage" /><Notice tone="bad">{s.error}</Notice></>
  if (!d) return <><PageHead title="Storage" /><Skeleton rows={4} height={96} /></>

  const edit = d.can_change
  const sv = d.server
  const total = sv.total ?? 0
  const folders = FOLDERS.filter(([k]) => k !== 'media').map(([k, label]) => ({ label, bytes: sv.folders[k] ?? 0 })).filter((f) => f.bytes > 0)
  const otherOurs = folders.reduce((n, f) => n + f.bytes, 0)
  const diskParts = [
    { label: 'Library files', bytes: sv.folders.media ?? 0, tone: 'var(--brand)' },
    { label: 'Other urPost files', bytes: otherOurs, tone: 'var(--gold)' },
    { label: 'Outside urPost (Docker images, other programs, the system)', bytes: sv.outside ?? 0, tone: 'var(--ink3)' },
    { label: 'Free', bytes: sv.free ?? 0, tone: 'var(--surface2)' },
  ]
  const here = d.here.reduce((n, r) => n + r.size, 0)
  const r2u = d.r2.usage
  const r2parts = r2u.parts
  const tidy = d.r2.last_tidy
  const daysN = Number(days), budgetN = Number(budget)
  const valid = Number.isInteger(daysN) && daysN >= 0 && daysN <= 30 && budgetN >= 1 && budgetN <= 1000
  const changed = valid && (daysN !== d.rules.offload_days || budgetN !== d.rules.r2_budget_gb || whenFull !== d.rules.offload_when_full)
  const save = () => void run(async () => {
    await api.saveStorage({ offload_days: daysN, offload_when_full: whenFull, r2_budget_gb: budgetN }); await s.reload()
  }, 'Saved')
  const saveBar = edit && (changed || !valid) && (
    <div className="storage-save">
      <button className="btn primary sm" disabled={!changed || busy} onClick={save}>Save rules</button>
      {!valid && <span className="faint">Days from 0 to 30, and R2 at least 1 GB.</span>}
    </div>
  )

  return (
    <>
      <PageHead title="Storage" lede="Where your recordings live, what uses the server disk, and when services that aired move off it. Replays stay on YouTube and Facebook either way." />

      <div className="storage-where">
        <div className="limit">
          <span className="faint">On this server</span>
          <span className="storage-big num">{size(here)}</span>
          <span className="faint">{d.here.length} recording{d.here.length === 1 ? '' : 's'}</span>
        </div>
        <div className="limit">
          <span className="faint">On the NAS</span>
          <span className="storage-big num">{size(d.nas.bytes)}</span>
          <span className="faint">{d.nas.connected ? `${d.nas.count} recording${d.nas.count === 1 ? '' : 's'}` : 'No NAS add-on connected'}</span>
        </div>
        <div className="limit">
          <span className="faint">Copies in R2</span>
          <span className="storage-big num">{d.r2.set && r2parts ? size(r2parts.recordings) : '—'}</span>
          <span className="faint">{d.r2.set ? (r2parts ? `plus ${size(r2parts.backups)} of backups` : 'Not measured yet') : 'R2 isn\'t set up'}</span>
        </div>
      </div>

      <Section title="Server disk" help="storage">
        {sv.error ? <Notice tone="bad">{sv.error}</Notice> : (
          <div className="limit">
            <div className="limit-head">
              <span className="row-title"><span className="num">{size(sv.used ?? 0)}</span> of <span className="num">{size(total)}</span> used</span>
              <Pill tone={d.disk_full ? 'warn' : 'ok'}>{Math.round(sv.pct ?? 0)}%</Pill>
            </div>
            <Split parts={diskParts} total={total || 1} label="What uses the server disk" />
            {folders.length > 0 && <p className="faint">Other urPost files: {folders.map((f) => `${f.label.toLowerCase()} ${size(f.bytes)}`).join(' · ')}.</p>}
            {d.disk_full && <p className="warn-ink">Over {d.rules.full_pct}%, so services that aired move to the NAS now, without the usual wait.</p>}
            {(sv.outside ?? 0) > (sv.used ?? 0) / 2 && <p className="faint">Most of the disk is used outside urPost's own files. That space is freed on the server itself, not here.</p>}
          </div>
        )}
      </Section>

      <Section title="Moving to the NAS" count={d.here.length || undefined}>
        {!d.nas.connected && (
          <Notice tone="warn">No NAS add-on is connected, so nothing moves. {can(me, 'addons.manage') && <button className="btn sm" onClick={() => go('addons')}>Open Add-ons</button>}</Notice>
        )}
        <div className="limit stack-s">
          <Field label="Move a service to the NAS this many days after it aired">
            <input className="input" type="number" inputMode="numeric" min={0} max={30} value={days} disabled={!edit || busy}
              onChange={(e) => setDays(e.target.value)} style={{ maxWidth: 120 }} />
          </Field>
          <label className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start', padding: 0, border: 0 }}>
            <input type="checkbox" style={BOX} checked={whenFull} disabled={!edit || busy} onChange={(e) => setWhenFull(e.target.checked)} />
            <span className="row-main"><span className="row-title">Don't wait when the server disk is over {d.rules.full_pct}%</span>
              <span className="faint">Services that aired move right away, the oldest first.</span></span>
          </label>
          {saveBar}
          <p className="faint">Only recordings of services that went out live move. Anything scheduled, waiting for a weekly service, or marked Keep stays here. Scheduling one that is on the NAS brings it back by itself.</p>
        </div>
        {d.here.length > 0 && <div className="list">{d.here.map((r) => <HereRow key={r.id} r={r} tz={tz} />)}</div>}
      </Section>

      <Section title="R2 copies">
        {!d.r2.set ? <Notice>R2 isn't set up. Add its login in Settings › Streambox to keep a second copy of each streambox recording and the nightly backup.</Notice> : (
          <div className="limit stack-s">
            {r2u.bytes === undefined ? <p className="faint">{r2u.error || 'Not measured yet. The bucket is listed once an hour.'}</p> : (
              <>
                <div className="limit-head">
                  <span className="row-title"><span className="num">{size(r2u.bytes)}</span> of the free <span className="num">{size(d.r2.free * GB)}</span></span>
                  <Pill tone={r2u.bytes > d.r2.budget * GB ? 'warn' : 'ok'}>{Math.round((r2u.bytes / (d.r2.free * GB)) * 100)}%</Pill>
                </div>
                <Split total={d.r2.free * GB} label="What is in R2" parts={[
                  { label: 'Recording copies', bytes: r2parts?.recordings ?? 0, tone: 'var(--brand)' },
                  { label: 'Backups (at most 7)', bytes: r2parts?.backups ?? 0, tone: 'var(--gold)' },
                  ...(r2parts?.other ? [{ label: 'Other', bytes: r2parts.other, tone: 'var(--ink3)' }] : []),
                  { label: 'Free', bytes: Math.max(0, d.r2.free * GB - r2u.bytes), tone: 'var(--surface2)' },
                ]} />
              </>
            )}
            <Field label="Keep R2 under (GB)">
              <input className="input" type="number" inputMode="decimal" min={1} step={0.5} value={budget} disabled={!edit || busy}
                onChange={(e) => setBudget(e.target.value)} style={{ maxWidth: 120 }} />
            </Field>
            {saveBar}
            <p className="faint">Above this, urPost removes copies of recordings deleted from the library first, then the oldest copies the NAS already has. A copy of a recording that is only on this server is never removed, and neither are backups.</p>
            {tidy.at && (
              <p className="faint">
                Last tidy {dateShort(tidy.at, tz)}: {tidy.error ? `R2 said “${tidy.error}”` : tidy.removed?.length ? `removed ${tidy.removed.length} cop${tidy.removed.length === 1 ? 'y' : 'ies'}, ${size(tidy.freed ?? 0)} freed` : 'nothing needed removing'}.
              </p>
            )}
            {tidy.over && !tidy.error && <Notice tone="warn">Still over the limit: the copies left are of recordings only on this server ({size(tidy.kept_here_only ?? 0)}). They become removable once those services air and move to the NAS.</Notice>}
            {edit && <div><button className="btn sm" disabled={busy} onClick={() => void run(async () => { const r = await api.tidyR2(); await s.reload(); if (!r.ok) throw new Error(r.error || 'R2 did not answer') }, 'R2 tidied')}><Icon name="history" size={16} />Tidy R2 now</button></div>}
          </div>
        )}
      </Section>

    </>
  )
}
