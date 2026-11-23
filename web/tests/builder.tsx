import React from 'react'
import { createRoot } from 'react-dom/client'
import '../src/styles.css'
import ThumbnailBuilder from '../src/screens/ThumbnailBuilder'
import { makeCoreDoc, initialStyle } from '../src/design/coreBuilder'
import { box, wrap, fontString, textHeight } from '../src/design/doc'

Object.assign(window, { coreTest: { makeCoreDoc, initialStyle, box, wrap, fontString, textHeight }, attached: [] })
createRoot(document.getElementById('root')!).render(<ThumbnailBuilder title="The Way Forward" seriesName="Sunday Service" mediaId={1} onClose={() => { document.body.dataset.closed = 'true' }} onAttach={async id => { const w = window as unknown as { attached: number[] }; w.attached.push(id); if (w.attached.length === 1) throw new Error('fixture attach failure') }} />)
