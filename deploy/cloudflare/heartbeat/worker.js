// urPost heartbeat: a free Cloudflare Worker that asks core every minute whether it is alive and, if a service is on air,
// whether its broadcaster is running. After FAIL_AFTER misses in a row it tells the team once (Telegram), and once more
// when core answers again. It holds no church data and writes to KV only when the state changes (the free plan allows
// 1,000 writes a day, a write every minute would be 1,440).
//
// Settings (wrangler.toml [vars] or `wrangler secret put`): CORE_URL, HEARTBEAT_TOKEN (secret), TELEGRAM_BOT_TOKEN (secret),
// TELEGRAM_CHAT_ID, FAIL_AFTER (default 3). KV namespace binding: STATE.

export function decide(prev, ok, failAfter) {
  // prev: {fails, alerted}. Returns {state, tell: 'down' | 'up' | null}.
  // Once the team has been told, a still-failing check changes nothing, so nothing is written (a write a minute would
  // pass the free plan's 1,000 a day after about 17 hours of outage).
  if (!ok && prev.alerted) return { state: prev, tell: null }
  const fails = ok ? 0 : (prev.fails || 0) + 1
  if (!ok && fails >= failAfter && !prev.alerted) return { state: { fails, alerted: true }, tell: 'down' }
  if (ok && prev.alerted) return { state: { fails: 0, alerted: false }, tell: 'up' }
  return { state: { fails, alerted: false }, tell: null }
}

async function check(env) {
  try {
    const r = await fetch(`${env.CORE_URL.replace(/\/$/, '')}/api/heartbeat`, {
      headers: { Authorization: `Bearer ${env.HEARTBEAT_TOKEN}` }, signal: AbortSignal.timeout(8000),
    })
    let why = `HTTP ${r.status}`
    if (!r.ok) { try { why = (await r.json()).problem || why } catch { /* keep the status */ } }
    return { ok: r.ok, why }
  } catch (e) {
    return { ok: false, why: 'no answer' }
  }
}

async function tell(env, text) {
  if (!env.TELEGRAM_BOT_TOKEN || !env.TELEGRAM_CHAT_ID) throw new Error('Heartbeat notifications are not configured')
  // Persist the transition only after Telegram accepts it. A rejected notification is retried next minute.
  try {
    const response = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/sendMessage`, {
      method: 'POST', headers: { 'content-type': 'application/json' }, signal: AbortSignal.timeout(8000),
      body: JSON.stringify({ chat_id: env.TELEGRAM_CHAT_ID, text }),
    })
    if (!response.ok || (await response.json()).ok !== true) throw new Error()
  } catch {
    // Do not put the bot URL (which carries its token) or the platform response into Worker logs.
    throw new Error('Heartbeat notification unconfirmed. The next check will retry if the condition persists.')
  }
}

export default {
  async scheduled(_event, env) {
    const { ok, why } = await check(env)
    const prev = JSON.parse((await env.STATE.get('beat')) || '{"fails":0,"alerted":false}')
    const { state, tell: what } = decide(prev, ok, Number(env.FAIL_AFTER || 3))
    if (what === 'down') await tell(env, `urPost isn't answering (${why}). If a service is due, check each channel for an existing broadcast before using the saved Plan B copy.`)
    if (what === 'up') await tell(env, 'urPost is answering again.')
    if (JSON.stringify(state) !== JSON.stringify(prev)) await env.STATE.put('beat', JSON.stringify(state))  // healthy minutes write nothing
  },
}
