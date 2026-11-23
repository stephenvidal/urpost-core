import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, type Content, type Me } from '../src/api'
import { StoreCtx } from '../src/store'
import { CoverPanel } from '../src/screens/CoverPanel'
import { WorkspaceCover } from '../src/screens/WorkspaceCover'
import '../src/styles.css'

const me: Me = { email: 'fixture@example.test', name: 'Fixture', role: 'owner', org: { id: 1, slug: 'fixture', name: 'Fixture', timezone: 'UTC' }, permissions: ['content.write', 'library.write', 'library.settings'] }
function Harness() {
  const [content, setContent] = useState<Content[]>([])
  const refresh = useCallback(async () => setContent(await api.content()), [])
  useEffect(() => { void refresh() }, [refresh])
  return <StoreCtx.Provider value={{ me, content, entries: [], channels: [], ready: true, refresh, go: () => {}, open: null, clearOpen: () => {} }}>
    {content[0] && <CoverPanel c={content[0]} />}
    <WorkspaceCover media={[{ id: 1, title: 'First', kind: 'image', filename: 'a.jpg', content_type: 'image/jpeg', size: 1, sha256: '', parent_id: null, created_at: '', design_id: null, keep: false, offloaded: false, restoring: false, moving: false }, { id: 2, title: 'Second', kind: 'image', filename: 'b.jpg', content_type: 'image/jpeg', size: 1, sha256: '', parent_id: null, created_at: '', design_id: null, keep: false, offloaded: false, restoring: false, moving: false }]} designs={[]} canUpload />
  </StoreCtx.Provider>
}
createRoot(document.getElementById('root')!).render(<Harness />)
