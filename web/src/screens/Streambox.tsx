import { useEffect, useState } from 'react'
import { api, can, type Cadence, type R2View, type SbFeed, type SbNewKey, type SbSlot } from '../api'
import { useStore } from '../store'
import { bytes, dateLong, dateShort, Empty, Field, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, timeOf, useDo, useLoad, useToast, type Tone } from '../ui'
import { CADENCE_OPTIONS } from './Services'

const FEED: Record<SbFeed['status'], { tone: Tone; label: string }> = {
  receiving: { tone: 'bad', label: 'Recording now' }, finishing: { tone: 'warn', label: 'Filing it' }, done: { tone: 'ok', label: 'Filed' }, failed: { tone: 'bad', label: 'Not filed' },
}

const when = (s: SbSlot, tz: string) => `${dateLong(s.scheduled_at, tz)}, ${timeOf(s.scheduled_at, tz)}`

function Where({ goes, tz }: { goes: SbFeed['goes_to']; tz: string }) {
  if (goes.where === 'slot' && goes.slot) return <>Airs {when(goes.slot, tz)} <span className="faint">· {goes.why}</span></>
  if (goes.where === 'library') return <>Stays in the library <span className="faint">· {goes.why}</span></>
  return <>Waits in the library and asks <span className="faint">· {goes.why}</span></>
}

/** The card on Home: is a feed coming in, where will the next one go, and what needs an answer. */
export function StreamboxCard() {
  const { go, me } = useStore()
  const sb = useLoad(() => api.streambox())
  const d = sb.data
  if (!d || (!d.enabled && !d.next && !d.feeds.length)) return null
  const live = d.feeds.find((f) => f.status === 'receiving')
  const asks = d.feeds.filter((f) => f.waiting).length
  return (
    <section>
      <div className="h-sec"><h2>Streambox</h2></div>
      <button className="row" onClick={() => go('streambox', asks ? { waiting: true } : undefined)}>
        <span className="row-main">
          {live ? <><span className="row-title">Recording now</span><span className="faint">{bytes(live.bytes)} so far{live.series ? ` · ${live.series}` : ''}</span></>
            : d.missed.length ? <><span className="row-title">No feed arrived</span><span className="faint">{d.missed[0].slot.series} · pick what airs that week</span></>
            : asks ? <><span className="row-title">{asks} recording{asks > 1 ? 's' : ''} waiting for a date</span><span className="faint">Tap to choose a date for {asks > 1 ? 'the first one' : 'it'}</span></>
            : d.next ? <><span className="row-title">Next feed: {d.next.series}</span><span className="faint">{d.next.why}{d.next.slot ? ` · ${dateShort(d.next.slot.scheduled_at, me.org.timezone)}` : ''}</span></>
            : <span className="row-title">Ready for the church box</span>}
        </span>
        {live ? <Pill tone="bad">Live</Pill> : d.missed.length || asks ? <Pill tone="warn">Needs you</Pill> : null}
        <span className="chev"><Icon name="chevron" size={20} /></span>
      </button>
    </section>
  )
}

export function StreamboxScreen() {
  const { me, open, clearOpen } = useStore()
  const tz = me.org.timezone
  const sb = useLoad(() => api.streambox())
  const { busy, run } = useDo()
  const toast = useToast()
  const [fresh, setFresh] = useState<SbNewKey | null>(null)
  const [moving, setMoving] = useState<SbFeed | null>(null)
  const d = sb.data
  const waiting = (d?.feeds ?? []).filter((f) => f.waiting)
  // Coming from the card on Home: go straight to choosing the date for the first recording that is waiting.
  useEffect(() => {
    if (open?.waiting && d) { if (waiting.length && can(me, 'schedule.edit')) setMoving(waiting[0]); clearOpen() }
  }, [open, d, waiting, clearOpen, me])
  const manage = !!d?.can_manage
  const edit = can(me, 'schedule.edit')
  const copy = async (text: string, what: string) => {
    try { await navigator.clipboard.writeText(text); toast(`${what} copied`) } catch { toast('Select it and copy it by hand', 'bad') }
  }
  if (!d) return <><PageHead title="Streambox" /><Skeleton rows={3} /></>
  return (
    <>
      <PageHead title="Streambox" lede="The church box pushes its video here. urPost records it as it is, files it in Studio and sets it up to air by each schedule. Nothing airs until an Admin approves it." />
      {!d.enabled && <Notice tone="warn">Recording is not switched on for this server yet, so a push would not be accepted. The server needs MediaMTX beside it (see the deploy notes).</Notice>}

      {d.missed.length > 0 && (
        <Section title="Needs you">
          <div className="list">
            {d.missed.map((m) => (
              <div className="row" key={m.slot.id}>
                <span className="row-main"><span className="row-title">No feed arrived for {m.slot.series}</span><span className="faint">{when(m.slot, tz)}. {when(m.empty, tz)} has nothing to air.</span></span>
                {edit && <>
                  <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.skipSlot(m.empty.id); await sb.reload() }, 'That week is skipped')}>Skip that week</button>
                  <EarlierPicker slot={m.empty} onDone={sb.reload} />
                </>}
              </div>
            ))}
          </div>
        </Section>
      )}

      {waiting.length > 0 && (
        <Section title="Waiting for a date" count={waiting.length}>
          <div className="list">
            {waiting.map((f) => (
              <div className="row" key={f.id}>
                <span className="row-main">
                  <span className="row-title">{f.series ?? 'Recording'} · {dateShort(f.started_at, tz)} {timeOf(f.started_at, tz)}</span>
                  <span className="muted">{f.goes_to.why}. It is in the library and won't air until you pick a date.</span>
                </span>
                {edit && <button className="btn sm primary" onClick={() => setMoving(f)}>Choose a date</button>}
              </div>
            ))}
          </div>
        </Section>
      )}

      <Section title="Where the next feed goes">
        {d.next ? (
          <div className="list"><div className="row"><span className="row-main">
            <span className="row-title">{d.next.series}</span>
            <span className="muted"><Where goes={{ where: d.next.where, why: d.next.why, slot: d.next.slot }} tz={tz} /></span>
          </span></div></div>
        ) : <p className="muted">Turn on "Recorded by the streambox" for a schedule below and it shows here.</p>}
      </Section>

      <Section title="Recent recordings" count={d.feeds.length || undefined}>
        {d.feeds.length === 0 ? <Empty icon="mic" title="Nothing recorded yet">When the box pushes, each recording shows here with where it will air.</Empty> : (
          <div className="list">
            {d.feeds.map((f) => (
              <div className="row" key={f.id}>
                <span className="row-main">
                  <span className="row-title">{f.series ?? 'Unmatched recording'} · {dateShort(f.started_at, tz)} {timeOf(f.started_at, tz)}</span>
                  <span className="muted">{f.status === 'done' ? <Where goes={f.goes_to} tz={tz} /> : f.status === 'receiving' ? `${bytes(f.bytes)} so far` : f.note ?? 'Working on it'}</span>
                  {f.status === 'done' && f.missing_s >= 5 && !f.note && <span className="faint">The feed broke while it came in: about {f.missing_s >= 90 ? `${Math.round(f.missing_s / 60)} minutes` : `${Math.round(f.missing_s)} seconds`} never arrived, so the recording skips. Use the box's own copy instead (open the service › Recording › Replace the recording).</span>}
                  {f.note && f.status === 'done' && <span className="faint">{f.note}</span>}
                  {f.r2 && <span className="faint">{f.r2 === 'copied' ? 'Backed up to R2' : f.r2 === 'copying' ? 'Copying to R2…' : `R2 copy failed: ${f.r2_error ?? ''}`}</span>}
                </span>
                {f.status === 'done' && f.missing_s >= 5 ? <Pill tone="warn">Skips</Pill> : <Pill tone={FEED[f.status].tone}>{FEED[f.status].label}</Pill>}
                {manage && f.r2 === 'failed' && <button className="btn sm" disabled={busy} onClick={() => void run(async () => { await api.retryR2(f.id); await sb.reload() }, 'Copying again')}>Retry R2 copy</button>}
                {edit && f.status === 'failed' && <button className="btn sm quiet danger" disabled={busy} onClick={() => void run(async () => { await api.removeFeed(f.id); await sb.reload() }, 'Removed from the list')}>Remove</button>}
                {edit && f.status !== 'failed' && <button className="btn sm" onClick={() => setMoving(f)}>{f.chosen ? 'Change again' : 'Change where it goes'}</button>}
              </div>
            ))}
          </div>
        )}
      </Section>

      <Section title="Schedules">
        <div className="list">
          {d.schedules.map((s) => (
            <div className="row" key={s.id}>
              <span className="row-main" style={{ minWidth: '9rem' }}><span className="row-title">{s.name}</span></span>
              <select className="select" style={{ width: 'auto', maxWidth: '60%', flex: '0 1 17rem' }} aria-label={`Recording for ${s.name}`} disabled={busy || !edit} value={s.recording_cadence}
                onChange={(e) => void run(async () => { await api.changeSeries(s.id, { recording_cadence: e.target.value as Cadence }); await sb.reload() }, 'Saved')}>
                {CADENCE_OPTIONS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
          ))}
          {d.schedules.length === 0 && <div className="row"><span className="muted">Add a schedule in Services first.</span></div>}
        </div>
      </Section>

      {manage && (
        <Section title="Box address and key">
          <HostField current={d.host} fromEnv={d.host_from_env} address={d.address} onSaved={sb.reload} />
          <p className="muted">Give the box this address and a key. A key is shown once, so copy it into the box right away. If the box can't take a key after the address, use the full address.</p>
          {d.keys.length > 0 && <div className="list">
            {d.keys.map((k) => (
              <div className="row" key={k.id}>
                <span className="row-main"><span className="row-title">{k.label || 'Key'} <span className="faint">k{k.id}</span></span>
                  <span className="faint">{k.last_used_at ? `Last used ${dateShort(k.last_used_at, tz)}` : 'Not used yet'}</span></span>
                <button className="btn sm quiet danger" disabled={busy} onClick={() => { if (window.confirm(`Turn off key "${k.label || k.id}"? The box can't record with it any more. You can make a new key any time.`)) void run(async () => { await api.revokeStreamboxKey(k.id); await sb.reload() }, 'Key turned off') }}>Turn off</button>
              </div>
            ))}
          </div>}
          <div><button className="btn" disabled={busy} onClick={() => void run(async () => { setFresh(await api.newStreamboxKey('Church box')); await sb.reload() })}><Icon name="key" size={18} />Make a new key</button></div>
        </Section>
      )}

      {manage && <R2Card />}

      {fresh && (
        <Sheet title="Your streambox key" eyebrow="Shown once" onClose={() => setFresh(null)}>
          <Notice tone="warn">Copy it now. urPost keeps only a fingerprint, so it can't show this key again.</Notice>
          <Field label="Server address"><input className="input" readOnly value={fresh.address ?? 'Set the public address first'} /></Field>
          <Field label="Stream key"><input className="input" readOnly value={fresh.stream_key} /></Field>
          <div className="cluster">
            <button className="btn primary" onClick={() => void copy(fresh.stream_key, 'Key')}>Copy key</button>
            {fresh.url && <button className="btn" onClick={() => void copy(fresh.url!, 'Full address')}>Copy full address</button>}
          </div>
        </Sheet>
      )}

      {moving && <MoveSheet feed={moving} tz={tz} onClose={() => setMoving(null)} onDone={async () => { setMoving(null); await sb.reload() }} />}
    </>
  )
}

function MoveSheet({ feed, tz, onClose, onDone }: { feed: SbFeed; tz: string; onClose: () => void; onDone: () => Promise<void> }) {
  const series = useLoad(() => api.series())
  const { busy, run } = useDo()
  const slots = (series.data ?? []).filter((s) => s.active).flatMap((s) => s.slots.filter((x) => x.status === 'open').map((x) => ({ s, x })))
    .sort((a, b) => +new Date(a.x.scheduled_at) - +new Date(b.x.scheduled_at))
  const go = (b: { slot_id?: number | null; library?: boolean }, done: string) => void run(async () => { await api.retargetFeed(feed.id, b); await onDone() }, done)
  return (
    <Sheet title="Where should it go?" eyebrow={`${feed.series ?? 'Recording'} · ${dateShort(feed.started_at, tz)}`} onClose={onClose}>
      <p className="muted">This changes only this recording. The schedule's own rule stays as it is.</p>
      <div className="list">
        {slots.map(({ s, x }) => <button key={x.id} className="row" disabled={busy} onClick={() => go({ slot_id: x.id }, 'Saved')}>
          <span className="row-main"><span className="row-title">{s.name}</span><span className="faint">{dateLong(x.scheduled_at, tz)}, {timeOf(x.scheduled_at, tz)}</span></span></button>)}
        {slots.length === 0 && <p className="muted">No dates are waiting for a recording.</p>}
        <button className="row" disabled={busy} onClick={() => go({ library: true }, 'It stays in the library')}><span className="row-main"><span className="row-title">Keep it in the library</span><span className="faint">Nothing is scheduled</span></span></button>
      </div>
      {feed.chosen && <div><button className="btn" disabled={busy} onClick={() => go({}, 'Back to the schedule rule')}>Back to the schedule rule</button></div>}
    </Sheet>
  )
}

/** A missed week: air an earlier recording instead. It becomes a new draft that an admin approves. */
function EarlierPicker({ slot, onDone }: { slot: SbSlot; onDone: () => Promise<void> }) {
  const { content, me } = useStore()
  const [open, setOpen] = useState(false)
  const { busy, run } = useDo()
  const earlier = content.filter((c) => c.kind === 'broadcast' && c.media_id && !c.archived_at).sort((a, b) => b.id - a.id).slice(0, 12)
  return (
    <>
      <button className="btn sm primary" onClick={() => setOpen(true)}>Use an earlier recording</button>
      {open && (
        <Sheet title="Use an earlier recording" eyebrow={`For ${dateShort(slot.scheduled_at, me.org.timezone)}`} onClose={() => setOpen(false)}>
          <p className="muted">It becomes a new draft with this week's words. An admin approves it before it airs; the original stays as it was.</p>
          <div className="list">
            {earlier.map((c) => <button key={c.id} className="row" disabled={busy} onClick={() => void run(async () => { await api.useEarlier(slot.id, c.id); setOpen(false); await onDone() }, 'Draft made. Approve it to air it')}>
              <span className="row-main"><span className="row-title">{c.title || `Recording ${c.id}`}</span></span></button>)}
            {earlier.length === 0 && <p className="muted">There is no earlier live recording yet.</p>}
          </div>
        </Sheet>
      )}
    </>
  )
}

/** The name the box pushes to. Saved here, so nothing has to be put in a settings file to try it. */
function HostField({ current, fromEnv, address, onSaved }: { current: string | null; fromEnv: boolean; address: string | null; onSaved: () => Promise<void> }) {
  const [v, setV] = useState(current ?? '')
  const { busy, run } = useDo()
  return (
    <form className="stack-s" onSubmit={(e) => { e.preventDefault(); void run(async () => { await api.setStreamboxHost(v); await onSaved() }, 'Saved') }}>
      <Field label="Server name (points straight at the VPS, not the tunnel name)">
        <input className="input" value={v} onChange={(e) => setV(e.target.value)} placeholder={fromEnv ? 'Set on the server; type here to override' : 'ingest.example.org'} />
      </Field>
      <div className="cluster"><button className="btn sm" disabled={busy}>Save name</button><span className="faint">{address ? `Address: ${address}` : 'No address yet'}</span></div>
    </form>
  )
}

/** Where the second copy of each recording goes. Saved here, sealed; the secret is never shown again. */
function R2Card() {
  const r = useLoad(() => api.r2())
  const { busy, run } = useDo()
  const toast = useToast()
  const d = r.data
  if (!d) return null
  return <R2Form key={d.configured ? d.key_id_tail + d.bucket : 'new'} d={d} busy={busy} onSave={(b) => run(async () => { await api.saveR2(b); await r.reload() }, 'Saved')}
    onTest={() => void run(async () => { await api.testR2(); toast('R2 answered: the login works') })}
    onRemove={() => { if (window.confirm('Remove the R2 login? Recordings already copied stay in the bucket; new ones are not copied.')) void run(async () => { await api.removeR2(); await r.reload() }, 'R2 login removed') }} />
}

function R2Form({ d, busy, onSave, onTest, onRemove }: { d: R2View; busy: boolean; onSave: (b: { account_id: string; bucket: string; prefix: string; key_id?: string; secret?: string }) => Promise<unknown>; onTest: () => void; onRemove: () => void }) {
  const [f, setF] = useState({ account: d.account_id, bucket: d.bucket, prefix: d.prefix, keyId: '', secret: '' })
  return (
    <Section title="Back up to Cloudflare R2">
      <p className="muted">Each recording is also copied to your R2 bucket. In Cloudflare: R2 › create a bucket, then Manage API tokens › create a token that can edit that bucket. Paste its access key id and secret here. {d.configured ? `Saved: key ending ${d.key_id_tail}, secret set.` : 'Nothing saved yet.'}</p>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); void onSave({ account_id: f.account, bucket: f.bucket, prefix: f.prefix, key_id: f.keyId, secret: f.secret }) }}>
        <Field label="Cloudflare account id"><input className="input" value={f.account} onChange={(e) => setF({ ...f, account: e.target.value })} autoComplete="off" required /></Field>
        <Field label="Bucket name"><input className="input" value={f.bucket} onChange={(e) => setF({ ...f, bucket: e.target.value })} autoComplete="off" required /></Field>
        <Field label="Folder inside the bucket (optional)"><input className="input" value={f.prefix} onChange={(e) => setF({ ...f, prefix: e.target.value })} autoComplete="off" /></Field>
        <Field label={d.configured ? 'Access key id (leave empty to keep)' : 'Access key id'}><input className="input" value={f.keyId} onChange={(e) => setF({ ...f, keyId: e.target.value })} autoComplete="off" required={!d.configured} /></Field>
        <Field label={d.configured ? 'Secret access key (leave empty to keep)' : 'Secret access key'}><input className="input" type="password" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} autoComplete="new-password" required={!d.configured} /></Field>
        <div className="cluster">
          <button className="btn primary" disabled={busy}>Save</button>
          {d.configured && <button type="button" className="btn" disabled={busy} onClick={onTest}>Test the login</button>}
          {d.configured && <button type="button" className="btn quiet danger" disabled={busy} onClick={onRemove}>Remove</button>}
        </div>
      </form>
    </Section>
  )
}
