import { useEffect, useState } from 'react'

/** On the staging stack (deploy/staging) every page says so, signed in or not, and the browser tab starts with
 *  "Staging", so nobody mistakes it for the church's app. Production shows nothing. */
export function StagingRibbon() {
  const [env, setEnv] = useState<string | null>(null)
  useEffect(() => {
    let off = false
    fetch('/api/health').then((r) => r.json()).then((h: { environment?: string }) => { if (!off) setEnv(h.environment ?? null) }).catch(() => undefined)
    return () => { off = true }
  }, [])
  useEffect(() => {
    if (env !== 'staging') return
    document.documentElement.classList.add('is-staging')
    const mark = () => { if (!document.title.startsWith('Staging')) document.title = `Staging · ${document.title}` }
    mark()
    const t = document.querySelector('title')
    const obs = t ? new MutationObserver(mark) : null
    if (t && obs) obs.observe(t, { childList: true })
    return () => { obs?.disconnect(); document.documentElement.classList.remove('is-staging') }
  }, [env])
  if (env !== 'staging') return null
  return <div className="staging-ribbon" role="note">Staging · test channels only</div>
}
