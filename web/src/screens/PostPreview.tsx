import { useEffect, useMemo, useState } from 'react'
import { api, type Platform } from '../api'
import { useStore } from '../store'
import { dateShort, timeOf } from '../ui'
import { PLATFORM_LABEL } from './PostAI'
import './PostPreview.css'

/** Where each platform cuts a post off behind "See more" / "more" in its feed (characters, then lines). Approximate:
 *  the platforms change these and measure in pixels, so the preview says "about". */
const CUT: Record<Platform, { chars: number; lines: number }> = { facebook: { chars: 480, lines: 5 }, instagram: { chars: 125, lines: 2 }, youtube: { chars: 160, lines: 2 } }

/** The first part a feed shows before "more": the platform's character cut, or its line cut, whichever comes first. */
export function feedCut(text: string, p: Platform): { shown: string; more: boolean } {
  const { chars, lines } = CUT[p]
  const byLines = text.split('\n').slice(0, lines).join('\n')
  let shown = byLines.length < text.length ? byLines : text
  if (shown.length > chars) {
    shown = shown.slice(0, chars)
    const sp = shown.lastIndexOf(' ')
    if (sp > chars * 0.6) shown = shown.slice(0, sp)
  }
  shown = shown.replace(/\s+$/, '')
  return { shown, more: shown.length < text.trim().length }
}

/** Hashtags, @names and links in the platform's link colour, like the feed shows them. */
function Rich({ text }: { text: string }) {
  const parts = text.split(/(#[\p{L}\p{N}_]+|@[\w.]+|https?:\/\/\S+)/u)
  return <>{parts.map((s, i) => (i % 2 ? <span key={i} className="pv-link">{s}</span> : s))}</>
}

function Avatar({ logo, name }: { logo: number | null; name: string }) {
  const initials = name.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase()).join('') || '•'
  return <span className="pv-av" aria-hidden="true">{logo ? <img src={`/api/library/${logo}/file`} alt="" /> : initials}</span>
}

function Media({ id, video, shape }: { id: number | null; video: boolean; shape: 'free' | 'square' | 'wide' }) {
  if (!id) return null
  return (
    <div className={`pv-media pv-${shape}`}>
      {video ? <video src={`/api/library/${id}/file`} muted playsInline preload="metadata" /> : <img src={`/api/library/${id}/file`} alt="" />}
    </div>
  )
}

type Props = {
  title: string
  text: string
  versions?: Partial<Record<Platform, string>>
  mediaId: number | null
  video?: boolean
  at?: string | null // when it goes out (or was sent); "Just now" when there's no time yet
  platforms?: Platform[] // the ones to offer; else the ones this church has connected
}

/** What the post will look like in each feed: the words each platform gets (its own version if there is one), the
 *  picture or video, and where the feed cuts it off behind "more". A look, not a promise: the platforms draw their
 *  own feeds and change them often. */
export function PostPreview({ title, text, versions, mediaId, video: given, at, platforms }: Props) {
  const { me, channels } = useStore()
  const [found, setFound] = useState<{ id: number; video: boolean } | null>(null)
  useEffect(() => {  // a picture or a video? The caller may not know; the library does.
    if (given !== undefined || !mediaId) return
    let live = true
    api.media(mediaId).then((m) => { if (live) setFound({ id: mediaId, video: m.content_type.startsWith('video/') || m.kind === 'recording' || m.kind === 'clip' }) }).catch(() => undefined)
    return () => { live = false }
  }, [mediaId, given])
  const video = given ?? (found?.id === mediaId ? found.video : false)
  const tz = me.org.timezone
  const live = channels.filter((c) => c.status !== 'removed')
  const offered = useMemo(() => {
    const want = platforms?.length ? platforms : (['facebook', 'instagram', 'youtube'] as Platform[]).filter((p) => live.some((c) => c.provider === p))
    const list = (want.length ? want : (['facebook', 'instagram'] as Platform[])).filter((p) => p !== 'youtube' || video)
    return list.length ? list : (['facebook'] as Platform[])
  }, [platforms, live, video])
  const [tab, setTab] = useState<Platform>(offered[0])
  const [open, setOpen] = useState(false)
  const p = offered.includes(tab) ? tab : offered[0]
  const words = (versions?.[p] ?? '').trim() ? versions![p]! : text
  const cut = feedCut(words, p)
  const chan = live.find((c) => c.provider === p)
  const name = chan?.external_name || chan?.name || me.org.name
  const handle = (chan?.external_name || me.org.name).toLowerCase().replace(/[^a-z0-9._]+/g, '')
  const logo = me.org.appearance?.logo_media_id ?? null
  const when = at ? `${dateShort(at, tz)} at ${timeOf(at, tz)}` : 'Just now'
  const body = open || !cut.more ? <Rich text={words} /> : <><Rich text={cut.shown} />… <button type="button" className="pv-more" onClick={() => setOpen(true)}>{p === 'facebook' ? 'See more' : 'more'}</button></>

  return (
    <section className="stack-s" aria-label="Preview">
      <div className="spread">
        <span className="eyebrow">Preview</span>
        {offered.length > 1 && (
          <div className="seg" role="tablist" aria-label="Platform">
            {offered.map((x) => <button key={x} type="button" role="tab" aria-selected={x === p} aria-pressed={x === p} onClick={() => { setTab(x); setOpen(false) }}>{PLATFORM_LABEL[x]}</button>)}
          </div>
        )}
      </div>
      <div className={`pv pv-${p}`} data-testid={`preview-${p}`}>
        {p === 'facebook' && (
          <>
            <header className="pv-head"><Avatar logo={logo} name={name} /><span className="pv-who"><b>{name}</b><span>{when} · <span aria-label="Public">🌐</span></span></span><span className="pv-dots" aria-hidden="true">···</span></header>
            <div className="pv-text">{words.trim() ? body : <span className="pv-dim">Your words show here.</span>}</div>
            <Media id={mediaId} video={video} shape="free" />
            <footer className="pv-bar" aria-hidden="true"><span>👍 Like</span><span>💬 Comment</span><span>↗ Share</span></footer>
          </>
        )}
        {p === 'instagram' && (
          <>
            <header className="pv-head"><Avatar logo={logo} name={name} /><span className="pv-who"><b>{handle}</b></span><span className="pv-dots" aria-hidden="true">···</span></header>
            {mediaId ? <Media id={mediaId} video={video} shape="square" /> : <div className="pv-nomedia">Instagram needs a picture or a video. Without one, this post is skipped on Instagram.</div>}
            <footer className="pv-icons" aria-hidden="true"><span>♡</span><span>💬</span><span>➤</span><span className="pv-save">🔖</span></footer>
            <div className="pv-text"><b>{handle}</b> {words.trim() ? body : <span className="pv-dim">Your caption shows here.</span>}</div>
            <div className="pv-time">{when}</div>
          </>
        )}
        {p === 'youtube' && (
          <>
            <Media id={mediaId} video={video} shape="wide" />
            <div className="pv-yt">
              <b className="pv-yt-title">{title || 'Video title'}</b>
              <header className="pv-head"><Avatar logo={logo} name={name} /><span className="pv-who"><b>{name}</b></span></header>
              <div className="pv-desc"><span className="pv-time">{when}</span><div className="pv-text">{words.trim() ? body : <span className="pv-dim">The description shows here.</span>}</div></div>
            </div>
          </>
        )}
      </div>
      <span className="faint">{cut.more && !open ? `About this much shows before “${p === 'facebook' ? 'See more' : 'more'}”. ` : ''}{p === 'instagram' && mediaId ? 'Instagram may crop a very tall or wide picture to fit its feed. ' : ''}The platforms draw their own feeds, so treat this as a close look, not an exact copy.</span>
    </section>
  )
}
