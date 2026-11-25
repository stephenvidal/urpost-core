import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/instrument-sans'
import '@fontsource/young-serif'
import '@fontsource/fredoka/500.css'
import '@fontsource/fredoka/600.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import './styles.css'
import { applyTheme, loadChoice } from './theme'

applyTheme(loadChoice())  // before the first paint, so there is no flash of the wrong colors

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)
