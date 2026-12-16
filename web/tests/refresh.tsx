import { createRoot } from 'react-dom/client'
import { useState } from 'react'
import { StoreCtx } from '../src/store'
import { ReviewSheet } from '../src/screens/Review'
import { Sheet } from '../src/ui'
import '../src/styles.css'

function Fixture() {
  const [tick, refresh] = useState(0)
  const [closed, close] = useState<number | null>(null)
  const me = { permissions: ['content.approve'], org: { name: 'Test', timezone: 'UTC' } }
  const item = { id: 12, media_id: null, kind: 'post', title: 'Example', latest_rev: 2, revisions: [
    { rev: 2, body: 'Review me', data: { source: { source_rev: 5 } }, approved: false },
  ] }
  return <StoreCtx.Provider value={{ me, content: [item], entries: [], channels: [], ready: true } as any}>
    <button id="poll" onClick={() => refresh(tick + 1)}>Refresh {tick}</button>
    {closed !== null ? <output>{closed}</output> : location.search === '?edit'
      ? <Sheet title="Edit" onClose={() => close(tick)}><textarea aria-label="Words" /></Sheet>
      : <ReviewSheet startId={12} onClose={() => close(tick)} />}
  </StoreCtx.Provider>
}

createRoot(document.getElementById('root')!).render(<Fixture />)
