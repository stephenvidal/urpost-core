import { useState } from 'react'
import { api, can, type Content, type Media } from '../api'
import { useStore } from '../store'
import { dateLong, Field, Icon, Notice, Pill, Section, timeOf, useDo, useLoad } from '../ui'

const VIDEO_EXT = ['mp4', 'm4v', 'mov', 'mkv', 'webm', 'ts', 'mpg', 'mpeg']
const AUDIO_EXT = ['mp3', 'm4a', 'wav', 'ogg', 'aac', 'flac']
const ext = (f: string) => f.toLowerCase().split('.').pop() ?? ''

/** What a file is, by type or extension (some uploads arrive as application/octet-stream). */
export function fileType(m: Media): 'video' | 'audio' | 'image' | 'other' {
  const t = m.content_type
  if (t.startsWith('image/')) return 'image'
  if (t.startsWith('audio/') || AUDIO_EXT.includes(ext(m.filename))) return 'audio'
  if (t.startsWith('video/') || VIDEO_EXT.includes(ext(m.filename))) return 'video'
  return 'other'
}

/** "Use this for…": what an upload can do, by what it is. The words and clips tools stay in their own sections below it. */
export function UsePanel({ m, onOpen }: { m: Media; onOpen: () => void }) {
  const { me, content } = useStore()
  const type = fileType(m)
  if (m.parent_id !== null || m.offloaded || type === 'other') return null
  return (
    <Section title="Use this for…">
      {type === 'video' && <ServiceUse m={m} existing={content.find((c) => c.media_id === m.id && c.kind === 'broadcast' && !c.archived_at)} onOpen={onOpen} />}
      {type === 'image' && <PictureUse m={m} onOpen={onOpen} />}
      {type === 'audio' && <ServiceUse m={m} sound existing={content.find((c) => c.media_id === m.id && c.kind === 'broadcast' && !c.archived_at)} onOpen={onOpen} />}
      {type === 'audio' && <p className="faint" style={{ marginTop: '.6rem' }}>Or transcribe it below. The words can then write posts and captions, and describe a picture to make.</p>}
      {type === 'video' && <p className="faint" style={{ marginTop: '.6rem' }}>Short clips, a transcript and post drafts come from the sections below.</p>}
      {(type === 'image' || type === 'video') && !can(me, 'content.write') && <p className="faint">Your role can look but not change these.</p>}
    </Section>
  )
}

function ServiceUse({ m, existing, onOpen, sound = false }: { m: Media; existing?: Content; onOpen: () => void; sound?: boolean }) {
  const { me, go, refresh } = useStore()
  const { busy, run } = useDo()
  const tz = me.org.timezone
  const series = useLoad(() => api.series())
  const [pick, setPick] = useState('')  // "<series>:<slot>" or ''
  const [made, setMade] = useState<(Content & { format_problem?: string | null }) | null>(null)
  const item = made ?? existing
  const chooses = can(me, 'schedule.edit')
  const open = (series.data ?? []).filter((s) => s.active).flatMap((s) => s.slots.filter((x) => x.status === 'open' && !x.chosen).map((x) => ({ key: `${s.id}:${x.id}`, label: `${x.default_title || s.name}, ${dateLong(x.scheduled_at, tz)} at ${timeOf(x.scheduled_at, tz)}`, slot: x })))
  const approved = item ? item.latest_approved_rev === item.latest_rev && item.latest_rev > 0 : false
  if (!can(me, 'content.write')) return null
  return (
    <div className="stack-s">
      <span className="row-title">{sound ? 'A service, as a cinematic video' : 'A live service'}</span>
      <p className="muted">{sound
        ? 'A sound recording (a Bible study, say) becomes a service draft. Its cinematic version (scripture on screen as it is read, in your colours) is what airs, once an Admin approves it.'
        : 'It plays at the time you choose as a live broadcast, exactly like a recording from the streambox. It starts as a draft: an Admin approves it first.'}</p>
      {item ? (
        <div className="stack-s">
          <div className="cluster"><Pill tone={approved ? 'ok' : 'gold'}>{approved ? 'Approved' : 'Waiting for approval'}</Pill><span className="muted">{item.title}</span></div>
          {item.airs && 'at' in item.airs && <span className="muted">{item.airs.state === 'waiting' ? (approved ? 'Taking' : 'Goes on air once approved:') : item.airs.state === 'aired' ? 'Went out:' : 'On the calendar:'} {dateLong(item.airs.at, tz)}, {timeOf(item.airs.at, tz)}{item.airs.series ? ` · ${item.airs.series}` : ''}</span>}
          {made?.format_problem && <Notice tone="warn">{made.format_problem}</Notice>}
          <div className="cluster">
            <button className="btn primary" onClick={() => { onOpen(); go('content', { content: item.id }) }}>{approved ? 'Open it' : 'Open it: title, thumbnail, approve'}</button>
            {approved && can(me, 'schedule.edit') && item.airs?.state === 'none' && <button className="btn" onClick={() => { onOpen(); go('calendar', { schedule: item.id }) }}>Schedule it</button>}
          </div>
        </div>
      ) : (
        <div className="stack-s">
          {chooses && (
            <Field label="Which date?">
              <select className="select" value={pick} onChange={(e) => setPick(e.target.value)}>
                <option value="">Choose the date later</option>
                {open.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
              </select>
            </Field>
          )}
          {chooses && open.length === 0 && series.data && <p className="faint">There are no open dates in your weekly services. Make one under Services › Schedules, or schedule this by hand once it is approved.</p>}
          <div><button className="btn primary" disabled={busy} onClick={async () => {
            const slot = open.find((o) => o.key === pick)?.slot
            const r = await run(() => api.useAsService(m.id, slot?.id, slot?.details_key), 'Made a service draft')
            if (r) { setMade(r); await refresh() }
          }}><Icon name="video" size={18} />Use as a service</button></div>
        </div>
      )}
    </div>
  )
}

function PictureUse({ m, onOpen }: { m: Media; onOpen: () => void }) {
  const { me, go, refresh } = useStore()
  const { busy, run } = useDo()
  return (
    <div className="stack-s">
      {can(me, 'library.settings') && (
        <div className="cluster"><button className="btn" disabled={busy} onClick={async () => { if (await run(() => api.saveBrandKit({ logo_media_id: m.id }), 'Now the logo')) await refresh() }}><Icon name="image" size={18} />Use as the logo</button></div>
      )}
      {can(me, 'content.write') && (
        <div className="cluster"><button className="btn" disabled={busy} onClick={async () => {
          const c = await run(() => api.createContent({ kind: 'post', title: m.title, body: '', media_id: m.id }), 'Made a post draft')
          if (c) { await refresh(); onOpen(); go('content', { content: c.id }) }
        }}><Icon name="spark" size={18} />Make a post with this picture</button></div>
      )}
      <p className="faint">To put it in a graphic, open Studio › New design and choose it as a picture layer.</p>
    </div>
  )
}
