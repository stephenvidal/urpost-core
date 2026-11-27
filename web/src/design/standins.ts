/** The words a template shows before a real service fills them in. They come from the church's own defaults (service
 *  name, usual speaker, day and time) instead of being written for one church. Set once after sign-in and on a change. */
export type StandIns = { service: string; speaker: string; when: string; whenShort: string; today: string }
export const standIns: StandIns = { service: 'Weekly service', speaker: 'Guest speaker', when: 'Sat · 11 AM', whenShort: 'Nov 30', today: 'Today · 11 AM' }

const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const clock = (t: string) => { const [h, m] = t.split(':').map(Number); const ap = h >= 12 ? 'PM' : 'AM'; return `${h % 12 || 12}${m ? ':' + String(m).padStart(2, '0') : ''} ${ap}` }
/** "11:00" → "11 AM", "19:30" → "7:30 PM". */
export const clockLabel = clock

export function setStandIns(c: { service_name: string; service_day: number; service_time: string; speaker: string }) {
  standIns.service = c.service_name || 'Weekly service'
  standIns.speaker = c.speaker || 'Guest speaker'
  standIns.when = `${DAYS[c.service_day] ?? 'Sat'} · ${clock(c.service_time)}`
  standIns.today = `Today · ${clock(c.service_time)}`
}
