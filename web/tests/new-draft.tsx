import { createRoot } from 'react-dom/client'
import { type Me } from '../src/api'
import { StoreCtx } from '../src/store'
import { ContentScreen } from '../src/screens/Content'
import '../src/styles.css'
const me: Me = { email: 'fixture@example.test', name: 'Fixture', role: 'owner', org: { id: 1, slug: 'fixture', name: 'Fixture', timezone: 'UTC' }, permissions: ['content.write'] }
createRoot(document.getElementById('root')!).render(<StoreCtx.Provider value={{ me, content: [], entries: [], channels: [], ready: true, refresh: async () => {}, go: () => {}, open: null, clearOpen: () => {} }}><ContentScreen /></StoreCtx.Provider>)
