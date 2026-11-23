import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { CoverPicker } from '../src/screens/CoverPicker'
import '../src/styles.css'

function Harness() {
  const [open, setOpen] = useState(true)
  const [writes, setWrites] = useState<number[]>([])
  return <><button onClick={() => setOpen(true)}>Open picker</button><output data-testid="writes">{writes.join(',')}</output>{open && <CoverPicker items={[{id: 1, name: 'First'}, {id: 2, name: 'Second'}]} onCancel={() => setOpen(false)} onUse={async id => { setWrites(w => [...w, id]); setOpen(false) }} />}</>
}
createRoot(document.getElementById('root')!).render(<Harness />)
