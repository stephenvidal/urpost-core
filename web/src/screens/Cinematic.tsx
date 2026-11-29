import { api, type CinematicSettings } from '../api'
import { useStore } from '../store'
import { Notice, PageHead, Section, Skeleton, useDo, useLoad } from '../ui'

const TYPES: Record<string, { label: string; hint: string }> = {
  study: { label: 'Bible studies', hint: 'Faceless studies: the screen shows the scripture and notes while the teacher is heard' },
  service: { label: 'Main services', hint: 'Usually filmed already, so most churches leave this off' },
  special: { label: 'Special services', hint: 'One-off services, conferences, revivals' },
}

const BOX = { width: 20, height: 20, marginTop: 2, accentColor: 'var(--brand)' } as const

/** Settings › Cinematic Bible study: which schedule types get a cinematic version, and whether it happens by itself. */
export function CinematicScreen() {
  const { go } = useStore()
  const s = useLoad(() => api.cinematicSettings())
  const { busy, run } = useDo()
  const v = s.data
  const save = (b: Partial<Pick<CinematicSettings, 'kinds' | 'auto_transcribe' | 'auto_recreate' | 'check_transcript'>>, msg: string) =>
    void run(async () => { await api.saveCinematic(b); await s.reload() }, msg)
  const edit = !!v?.can_edit
  return (
    <>
      <PageHead title="Cinematic Bible study" lede="A recorded study re-made as a calm, reverent video: the teacher's own voice, each scripture on screen the moment it is read, a few key lines and study notes, in your church's colours." />
      {v === undefined || v === null ? <Skeleton rows={4} /> : (
        <>
          {(!v.addon || !v.transcribe_addon) && (
            <Notice tone="warn">
              {!v.addon && !v.transcribe_addon ? 'Turn on the Transcripts and Cinematic Bible study add-ons first.' : !v.addon ? 'Turn on the Cinematic Bible study add-on first.' : 'Turn on the Transcripts add-on first: the video is timed from its word timings.'}
              {' '}<button className="btn sm" onClick={() => go('addons')}>Open Add-ons</button>
            </Notice>
          )}
          {v.addon && !v.ai && <Notice>No AI key yet, so it shows only the scripture it hears named or quoted. Add the key under Add-ons › AI drafts and it also picks key lines, study notes and the parts of the teaching.</Notice>}
          <Section title="Which services">
            <div className="list">
              {v.types.map((k) => (
                <label key={k} className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
                  <input type="checkbox" style={BOX} checked={v.kinds.includes(k)} disabled={!edit || busy}
                    onChange={(e) => save({ kinds: e.target.checked ? [...v.kinds, k] : v.kinds.filter((x) => x !== k) }, `${TYPES[k]?.label ?? k} ${e.target.checked ? 'included' : 'left out'}`)} />
                  <span className="row-main"><span className="row-title">{TYPES[k]?.label ?? k}</span><span className="faint">{TYPES[k]?.hint}</span></span>
                </label>
              ))}
            </div>
            <p className="faint">A schedule's type is set in Services › Schedules. Any one service can still be re-made by hand from its sheet.</p>
          </Section>
          <Section title="Before the video">
            <div className="list">
              <label className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
                <input type="checkbox" style={BOX} checked={v.check_transcript} disabled={!edit || busy}
                  onChange={(e) => save({ check_transcript: e.target.checked }, e.target.checked ? 'Transcripts are checked first' : 'Videos are made without a check')} />
                <span className="row-main"><span className="row-title">Check the transcript first</span><span className="faint">
                  {v.ai ? 'Your AI lists names, Bible books and words that look misheard, and the words the speech tool doubted. A person confirms or corrects each one, then the video is made.' : 'With no AI key, only the words the speech tool doubted are listed. A person confirms or corrects each one, then the video is made.'}
                  {' '}Fixes marked “Remember” go into Brand voice › Transcript fixes, so new transcripts are corrected by themselves once it is approved.</span></span>
              </label>
            </div>
            {v.check_transcript && v.auto_recreate && <p className="faint">With “Make the cinematic version” on, the video waits for a person to finish the check. A transcript with nothing to check goes straight on.</p>}
          </Section>
          <Section title="By itself">
            <div className="list">
              <label className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
                <input type="checkbox" style={BOX} checked={v.auto_transcribe} disabled={!edit || busy || v.auto_recreate}
                  onChange={(e) => save({ auto_transcribe: e.target.checked }, e.target.checked ? 'Transcripts start by themselves' : 'Transcripts wait for a person')} />
                <span className="row-main"><span className="row-title">Transcribe new recordings</span><span className="faint">{v.auto_recreate ? 'On, because the cinematic version is made from the transcript.' : 'When a recording arrives for one of these services, its transcript starts without anyone asking.'}</span></span>
              </label>
              <label className="row" style={{ cursor: edit ? 'pointer' : 'default', alignItems: 'flex-start' }}>
                <input type="checkbox" style={BOX} checked={v.auto_recreate} disabled={!edit || busy}
                  onChange={(e) => save({ auto_recreate: e.target.checked }, e.target.checked ? 'Cinematic versions start by themselves' : 'Cinematic versions wait for a person')} />
                <span className="row-main"><span className="row-title">Make the cinematic version</span><span className="faint">Once the transcript is ready, the video is made too. It comes back as a draft of the service.</span></span>
              </label>
            </div>
            {v.since && (v.auto_transcribe || v.auto_recreate) && <p className="faint">Only recordings that arrive from now on are picked up. Older ones can be done by hand from their service.</p>}
          </Section>
          <Section title="What stays in your hands">
            <ul className="muted" style={{ margin: 0, paddingLeft: 18 }}>
              <li>Nothing airs by itself. The cinematic version is a new revision of the service, and an Admin approves it like any other change.</li>
              <li>The original recording is kept. Its sheet can switch back to it at any time.</li>
              <li>A verse is shown only if it is a real verse, and a key line only if those are the teacher's exact words.</li>
              <li>The work waits while a service is on air or about to start.</li>
            </ul>
          </Section>
          {!edit && <p className="muted">Only an owner or admin changes these.</p>}
        </>
      )}
    </>
  )
}
