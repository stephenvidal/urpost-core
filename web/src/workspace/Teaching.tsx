import { useEffect, useRef, useState } from 'react'
import { call } from '../api'
import { useStore } from '../store'
import { dateShort, Empty, Field, Glyph, Icon, Notice, PageHead, Pill, Section, Sheet, Skeleton, useDo, useLoad, useToast } from '../ui'

type Release = {
  id: number; rev: number; key: string; title: string; audio: boolean; path: string; published: string
  topics: string[]; references: string[]; available: boolean
}
type Collection = { path: string; feed_enabled: boolean; entries: Release[] }
type Preview = {
  title: string; media_id: number; rev: number; duration: number; fingerprint: string; type: string; series: string
  audio: 'ready' | 'working' | 'failed' | 'none'; articles: { id: number; title: string; rev: number; body: string }[]
  references: string[]; lines: { start: number; end: number; text: string }[]
}
const base = '/api/teaching'
const clock = (t: number) => Math.floor(t/60) + ':' + String(Math.floor(t%60)).padStart(2,'0')

export function TeachingScreen() {
  const { content, me, open, go } = useStore()
  const { data, reload, error } = useLoad(() => call<Collection>('GET', base))
  const { run, busy } = useDo()
  const [remove, setRemove] = useState<Release | null>(null)
  const [embed, setEmbed] = useState(false)
  const [review, setReview] = useState(open?.content && open?.rev ? { id: open.content, rev: open.rev } : null)
  const [query, setQuery] = useState('')
  const [latest, setLatest] = useState('')
  const toast = useToast()
  if (error) return <Notice tone="warn">{error} <button className="btn sm" onClick={reload}>Reload</button></Notice>
  if (!data) return <Skeleton />
  const available = data.entries.filter(e => e.available)
  const blocked = (id: number) => data.entries.some(e => e.id === id)
  const choices = content.filter(c => c.kind === 'broadcast' && c.latest_approved_rev && c.media_id && !c.archived_at && !blocked(c.id))
  const selected = review && !blocked(review.id) ? review : null
  const withdraw = async (row: Release) => {
    const ok = await run(() => call('DELETE', base + '/releases/' + row.key), 'Release withdrawn')
    if (ok) { setRemove(null); setReview(null); setLatest(''); await reload() }
  }
  const copy = async (value: string) => {
    try { await navigator.clipboard.writeText(value); toast('Copied') }
    catch { toast('Select the text and copy it from the field.', 'bad') }
  }
  const url = window.location.origin + data.path
  const code = '<iframe title="Teaching archive" src="' + url + '" width="100%" height="800" loading="lazy"></iframe>'
  return <>
    <button className="back" onClick={() => { if (selected) { setReview(null); setQuery('') } else go('create') }}><Icon name="chevron" size={16} />{selected ? 'Teaching archive' : 'Create'}</button>
    {selected ? <Review key={selected.id + '-' + selected.rev} {...selected} feed={data.feed_enabled} done={async row => {
      setReview(null); setLatest(row.path); await reload(); document.getElementById('main')?.scrollTo({ top: 0 })
    }} /> : <>
      <PageHead eyebrow="Create" title="Teaching archive" lede="Share a searchable recording, captions and the exact passages people remember.">
        {available.length > 0 && <><a className="btn primary" href={data.path} target="_blank" rel="noreferrer">Open archive <Icon name="link" size={17} /></a>
          <button className="btn" onClick={() => setEmbed(true)}>Share & embed</button></>}
      </PageHead>
      {latest && <Notice tone="ok">Release ready. <a href={latest} target="_blank" rel="noreferrer">View the teaching</a></Notice>}
      {window.__URPOST_DEMO__ && <Notice>Private sample only. Try “The extra chair” for a narrated service, then search for “Luke” in the archive. Nothing leaves this preview.</Notice>}
      <div className="studio-columns">
        <section className="stack">
          <Section title="Choose an approved recording">
            {choices.length ? <div className="stack-s">
              <input className="input" type="search" placeholder="Search approved recordings" aria-label="Search approved recordings" value={query} onChange={e => setQuery(e.target.value)} />
              <div className="list">{choices.filter(c => c.title.toLowerCase().includes(query.toLowerCase())).map(c => <button key={c.id} className="row" onClick={() => setReview({ id: c.id, rev: c.latest_approved_rev! })}>
                <Glyph name="video" /><span className="row-main"><span className="row-title">{c.revisions.find(r => r.rev === c.latest_approved_rev)?.title || c.title}</span>
                  <span className="muted">Approved revision {c.latest_approved_rev}{c.latest_rev !== c.latest_approved_rev && ' · Newer draft'}</span></span>
                <Icon name="chevron" />
              </button>)}</div>
              {!choices.some(c => c.title.toLowerCase().includes(query.toLowerCase())) && <p className="muted">No matching recordings.</p>}
            </div> : <Empty icon="video" title="No more approved recordings">Approve a service with a complete transcript to share it here.</Empty>}
          </Section>
          <p className="muted">An Owner or Admin must review each release. Existing broadcasts keep their original privacy settings.</p>
        </section>
        <Section title={'Releases (' + data.entries.length + ')'}>
          {data.entries.length ? <div className="stack">{data.entries.map(row => <div className="card stack-s" key={row.key}>
            <div className="spread"><Pill tone={row.available ? 'ok' : 'warn'}>{!row.available ? 'Hidden · Check source' : window.__URPOST_DEMO__ ? 'Demo only' : 'Public'}</Pill><span className="faint">{dateShort(row.published, me.org.timezone)}</span></div>
            <h3>{row.title}</h3><p className="muted">Revision {row.rev} · Transcript & captions{row.audio && ' · Podcast'}</p>
            <div className="cluster">{[...row.topics, ...row.references].map((t,i) => <Pill key={i}>{t}</Pill>)}</div>
            <div className="cluster">{row.available ? <a className="btn sm" href={row.path} target="_blank" rel="noreferrer">View teaching</a> :
              <button className="btn sm" onClick={() => go('service', { content: row.id })}>Open service</button>}
              <button className="btn sm quiet" onClick={() => setRemove(row)}>Withdraw</button>
            </div>
          </div>)}</div> : <Empty icon="library" title="Your archive is private">A page appears only after you explicitly release a recording.</Empty>}
        </Section>
      </div>
    </>}
    {remove && <Sheet title="Withdraw this release?" onClose={() => setRemove(null)}>
      <p>Links to “{remove.title}”, its captions and its podcast episode will stop working. Previously downloaded copies and other channels are unaffected.</p>
      <div className="cluster"><button className="btn danger" disabled={busy} onClick={() => void withdraw(remove)}>Withdraw release</button><button className="btn" onClick={() => setRemove(null)}>Keep it</button></div>
    </Sheet>}
    {embed && <Sheet title="Share your archive" onClose={() => setEmbed(false)}>
      <div className="stack">{[[url,'Archive address'],[code,'Website embed'],...(available.some(r => r.audio) ? [[url+'/feed.xml','Podcast RSS feed']] : [])].map(([value,name]) =>
        <div key={name} className="stack-s"><Field label={name}><textarea className="textarea code" value={value} readOnly rows={name.includes('embed') ? 4 : 2} onFocus={e => e.target.select()} /></Field>
          <button className="btn" onClick={() => void copy(value)}>Copy {name.toLowerCase()}</button></div>)}</div>
    </Sheet>}
  </>
}

function Review({ id, rev, done, feed }: { id: number; rev: number; done: (row: Release) => Promise<void>; feed: boolean }) {
  const { go } = useStore()
  const api = base + '/' + id
  const { data, reload, error } = useLoad(() => call<Preview>('GET', api + '/preview?rev=' + rev))
  const [topics, setTopics] = useState('')
  const [article, setArticle] = useState<number | null>(null)
  const [audio, setAudio] = useState(false)
  const [confirm, setConfirm] = useState('')
  const player = useRef<HTMLVideoElement>(null)
  const { busy, run } = useDo()
  useEffect(() => {
    if (data?.audio !== 'working') return
    const id = setInterval(() => { if (!document.hidden) void reload() }, 4000)
    return () => clearInterval(id)
  }, [data?.audio, reload])
  useEffect(() => { document.getElementById('main')?.scrollTo({ top: 0 }) }, [])
  if (error) return <div className="stack"><Notice tone="warn">{error}</Notice>
    <div className="cluster"><button className="btn" onClick={() => go('service', { content: id, svc: 'after' })}>Open service</button>
      <button className="btn" onClick={reload}>Check again</button></div></div>
  if (!data) return <Skeleton />
  const pin = { rev, fingerprint: data.fingerprint }
  const ready = data.audio === 'ready'
  const articleData = data.articles.find(x => x.id === article)
  const tags = topics.split(',').map(t => t.trim()).filter(Boolean)
  const current = JSON.stringify([data.fingerprint, tags, audio, article])
  const prepare = async () => {
    if (await run(() => call('POST', api + '/audio', pin))) await reload()
  }
  const release = async () => {
    const row = await run(() => call<Release>('POST', api + '/release', { ...pin, publish_full: true, audio, topics: tags, article }))
    if (row) await done(row)
  }
  return <>
    <PageHead eyebrow={'Review release · Revision ' + rev} title={data.title} lede={'Full recording · ' + clock(data.duration) + (data.series ? ' · ' + data.series : '')} />
    <div className="studio-columns">
      <div className="stack">
        <video ref={player} className="studio-player" playsInline controls preload="metadata" src={'/api/library/' + data.media_id + '/file?inline=true'} />
        <Section title="Check the transcript">
          <p className="muted">Play any line from its timestamp. The full text will be searchable.</p>
          <div className="cue-list" aria-label="Transcript">{data.lines.map((l,i) => <button key={i} onClick={() => {
            if (player.current) { player.current.currentTime = l.start; void player.current.play().catch(() => {}) }
          }}><b>{clock(l.start)}</b><span>{l.text}</span></button>)}</div>
        </Section>
        {data.references.length > 0 && <div className="cluster"><span className="muted">Named references</span>{data.references.map(t => <Pill key={t}>{t}</Pill>)}</div>}
      </div>
      <div className="stack">
        <div className="card stack">
          <h3>What people will find</h3>
          <p className="muted">Recording, searchable transcript and two caption formats.</p>
          <Field label="Topics (optional)"><input className="input" placeholder="Hospitality, friendship" maxLength={420} value={topics} onChange={e => setTopics(e.target.value)} /></Field>
          {tags.length > 8 && <Notice tone="warn">Choose up to eight topics.</Notice>}
          {data.articles.length ? <Field label="Include an approved article"><select className="select" value={article ?? ''} onChange={e => setArticle(Number(e.target.value) || null)}>
            <option value="">No article</option>{data.articles.map(a => <option value={a.id} key={a.id}>{a.title} · Revision {a.rev}</option>)}</select></Field> :
            <button className="btn" onClick={() => go('week', { content: id, rev })}>Create an article in Weekly studio</button>}
          {articleData && <p className="week-text">{articleData.body}</p>}
        </div>
        <div className="card stack">
          <div className="spread"><h3>Podcast</h3><Pill>{ready ? 'Listen before release' : 'Optional'}</Pill></div>
          {!feed ? <p className="muted">Configure the server’s public HTTPS address to enable podcast feeds.</p> : ready ? <>
            <audio controls preload="metadata" style={{ width:'100%' }} src={api + '/audio?rev=' + rev + '&fingerprint=' + data.fingerprint} />
            <label className="check"><input type="checkbox" checked={audio} onChange={e => setAudio(e.target.checked)} />Include this MP3 in the podcast RSS feed</label>
          </> : <>
            <p className="muted">Make a private audio preview. You can choose to add it to the feed after listening.</p>
            {data.audio === 'failed' && <Notice tone="warn">Encoding stopped. Check the audio track and wait for any live service to finish.</Notice>}
            <button className="btn" disabled={busy || data.audio === 'working'} onClick={() => void prepare()}><Icon name="mic" size={17} />{data.audio === 'working' ? 'Preparing audio…' : 'Prepare audio preview'}</button>
          </>}
        </div>
        <Notice tone="warn">{window.__URPOST_DEMO__ ? 'Practice release inside this demo only.' : 'This makes the original file and its metadata public, even if the broadcast was private or unlisted.'} Downloads can be kept after withdrawal.</Notice>
        <label className="check"><input type="checkbox" checked={confirm === current} onChange={e => setConfirm(e.target.checked ? current : '')} />I reviewed the recording, transcript and selected extras and have permission to share them.</label>
        <button className="btn primary" disabled={busy || confirm !== current || tags.length > 8 || (audio && !ready)} onClick={() => void release()}>
          {window.__URPOST_DEMO__ ? 'Release to demo archive' : 'Release publicly'}</button>
      </div>
    </div>
  </>
}
