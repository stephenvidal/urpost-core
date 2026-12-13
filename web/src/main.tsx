// Every font the white-label list offers is bundled (fontsource): no third-party font requests. A file is only fetched when used.
import '@fontsource-variable/bodoni-moda/opsz.css'
import '@fontsource-variable/bodoni-moda/opsz-italic.css'
import '@fontsource-variable/hanken-grotesk'
import '@fontsource-variable/playfair-display/wght.css'
import '@fontsource-variable/playfair-display/wght-italic.css'
import '@fontsource/young-serif'
import '@fontsource-variable/fraunces/wght.css'
import '@fontsource-variable/fraunces/wght-italic.css'
import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/montserrat'
import '@fontsource-variable/instrument-sans'
import '@fontsource-variable/inter'
import '@fontsource-variable/source-sans-3'
import '@fontsource/atkinson-hyperlegible/400.css'
import '@fontsource/atkinson-hyperlegible/700.css'
import '@fontsource-variable/nunito-sans'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './styles.css'
import './workspace.css'
import { applyLook, loadLook } from './theme'

applyLook(loadLook(), Intl.DateTimeFormat().resolvedOptions().timeZone)  // before the first paint, so there is no flash of the wrong colors

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
