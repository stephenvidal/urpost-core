import { useEffect, useState } from 'react'
import { api, can, type LiveRoomData } from '../api'
import { useStore } from '../store'
import { Icon, Pill } from '../ui'
import './LiveRoom.css'

/** The control room's one read. Polls every few seconds while a service is on air, slowly otherwise. */
export function useLiveRoom() {
  const [room, setRoom] = useState<LiveRoomData | null | undefined>(undefined)
  const [error, setError] = useState('')
  const [bump, setBump] = useState(0)
  const onAir = !!room && !room.ended
  useEffect(() => {
    let off = false
    const read = async () => {
      try { const r = await api.liveRoom(); if (!off) { setRoom(r.broadcast); setError('') } }
      catch (e) { if (!off) setError(e instanceof Error ? e.message : String(e)) }
    }
    void read()
    const t = window.setInterval(() => void read(), onAir ? 4000 : 30_000)
    return () => { off = true; window.clearInterval(t) }
  }, [onAir, bump])
  return { room, error, reload: () => setBump((n) => n + 1) }
}

export const mmss = (s: number) => {
  const n = Math.max(0, Math.round(s))
  return n >= 3600 ? `${Math.floor(n / 3600)}:${String(Math.floor(n % 3600 / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}` : `${Math.floor(n / 60)}:${String(n % 60).padStart(2, '0')}`
}

/** A bar on Home while a service is on air (or just finished), leading to the control room. */
export function OnAirBar() {
  const { go, me } = useStore()
  const { room } = useLiveRoom()
  if (!room || !can(me, 'schedule.edit') && !can(me, 'content.approve')) return null
  return (
    <button className={`onair ${room.ended ? 'done' : ''}`} onClick={() => go('live')}>
      <Pill tone={room.ended ? 'ok' : 'live'}>{room.ended ? 'Ended' : 'On air'}</Pill>
      <b className="clip">{room.title}</b>
      <span className="faint">{room.position_s != null ? mmss(room.position_s) : ''}</span>
      <span className="go">Control room<Icon name="chevron" size={16} /></span>
    </button>
  )
}
