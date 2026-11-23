import { useState } from 'react'
import { ApiError, api, type DesignRow, type Media } from '../api'
import { Notice, useLoad } from '../ui'
import { CoverPicker } from './CoverPicker'

export function WorkspaceCover({ media, designs, canUpload }: { media: Media[]; designs: DesignRow[]; canUpload: boolean }) {
  const settings = useLoad(() => api.thumbnailSettings())
  const [choosing, setChoosing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [clearing, setClearing] = useState(false)
  const items = [...designs.filter(d => d.media_id).map(d => ({ id: d.media_id!, name: d.name })), ...media.filter(m => !m.design_id && !m.offloaded && ['image/jpeg', 'image/png'].includes(m.content_type)).map(m => ({ id: m.id, name: m.title }))]
  const save = async (id: number | null) => {
    if (!settings.data || settings.error) return
    setBusy(true); setError('')
    try {
      await api.setThumbnailSettings(id, settings.data.version)
      await settings.reload(); setChoosing(false); setClearing(false)
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) {
        setChoosing(false); setClearing(false); await settings.reload()
        setError('The workspace default changed. Review the refreshed version before choosing again; nothing was retried.')
      } else setError(e instanceof Error ? e.message : String(e))
      throw e
    } finally { setBusy(false) }
  }
  return <section className="thumb-panel stack-s" aria-label="Workspace default cover">
    <span className="eyebrow">Workspace upcoming cover</span>
    <p className="muted">Optional default for new broadcasts. Existing drafts and approvals never change when this changes.</p>
    {settings.error ? <Notice tone="warn">Could not load workspace default. {settings.error} <button type="button" className="btn sm" onClick={() => void settings.reload()}>Refresh</button></Notice> : !settings.data ? <span className="faint">Loading…</span> : <>
      {settings.data.upcoming_thumbnail_id ? <div className="thumb-now"><img src={`/api/library/${settings.data.upcoming_thumbnail_id}/file`} alt="Current workspace default" /></div> : <span className="faint">No default selected.</span>}
      <span className="faint">Version {settings.data.version}</span>
      <div className="cluster"><button className="btn sm" type="button" disabled={busy} onClick={() => { setChoosing(true); setClearing(false); setError('') }}>Choose default</button>
        {settings.data.upcoming_thumbnail_id && !clearing && <button className="btn sm quiet" type="button" disabled={busy} onClick={() => { setClearing(true); setChoosing(false) }}>Clear default</button>}
        {clearing && <><button className="btn sm danger" type="button" disabled={busy} onClick={() => void save(null).catch(() => {})}>Confirm clear</button><button className="btn sm" type="button" onClick={() => setClearing(false)}>Cancel</button></>}
      </div>
      {choosing && <CoverPicker items={items} canUpload={canUpload} onCancel={() => setChoosing(false)} onUse={save} />}
    </>}
    {error && <Notice tone="warn">{error}</Notice>}
  </section>
}
