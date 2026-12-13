// Run: node --test deploy/cloudflare/heartbeat/worker.test.mjs
import test from 'node:test'
import assert from 'node:assert/strict'
import worker, { decide } from './worker.js'

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)

test('three misses in a row tell the team once', () => {
  let s = { fails: 0, alerted: false }
  const told = []
  for (let i = 0; i < 3; i++) { const r = decide(s, false, 3); s = r.state; told.push(r.tell) }
  assert.deepEqual(told, [null, null, 'down'])
  assert.deepEqual(s, { fails: 2 + 1, alerted: true })
})

test('after the alert a still-failing check changes nothing, so no KV write', () => {
  const prev = { fails: 3, alerted: true }
  for (let i = 0; i < 1500; i++) {
    const r = decide(prev, false, 3)
    assert.equal(r.tell, null)
    assert.ok(same(r.state, prev), 'state must be unchanged')
  }
})

test('recovery tells once and resets', () => {
  const r = decide({ fails: 3, alerted: true }, true, 3)
  assert.equal(r.tell, 'up')
  assert.deepEqual(r.state, { fails: 0, alerted: false })
})

test('a healthy minute writes nothing new', () => {
  const prev = { fails: 0, alerted: false }
  const r = decide(prev, true, 3)
  assert.equal(r.tell, null)
  assert.ok(same(r.state, prev))
})

test('a blip that recovers before the limit resets the count', () => {
  assert.deepEqual(decide({ fails: 2, alerted: false }, true, 3).state, { fails: 0, alerted: false })
})

test('the scheduled handler retries rejected alerts and records each confirmed transition once', async (t) => {
  let saved, healthy = false, accept = false
  const attempts = [], accepted = []
  const env = {
    CORE_URL: 'https://example.invalid/', HEARTBEAT_TOKEN: 'test-heartbeat', TELEGRAM_BOT_TOKEN: 'test-bot',
    TELEGRAM_CHAT_ID: 'test-chat', STATE: {
      get: async () => saved, put: async (key, data) => { assert.equal(key, 'beat'); saved = data },
    },
  }
  // Both the outside check and the messaging service are simulated. No credentials or network access.
  t.mock.method(globalThis, 'fetch', async (url, request) => {
    if (url === 'https://example.invalid/api/heartbeat') {
      assert.equal(request.headers.Authorization, 'Bearer test-heartbeat')
      if (!healthy) throw new Error('offline')
      return Response.json({ ok: true })
    }
    assert.equal(url, 'https://api.telegram.org/bottest-bot/sendMessage')
    const { chat_id, text } = JSON.parse(request.body)
    assert.equal(chat_id, 'test-chat')
    attempts.push(text)
    if (accept) accepted.push(text)
    return Response.json({ ok: accept }, { status: accept ? 200 : 429 })
  })
  const check = () => worker.scheduled(null, env)
  await check()
  await check()
  assert.equal(attempts.length, 0)
  await assert.rejects(check(), /notification unconfirmed/)
  assert.deepEqual(JSON.parse(saved), { fails: 2, alerted: false })
  accept = true
  await check()
  await check()
  assert.equal(accepted.length, 1)
  assert.match(accepted[0], /saved Plan B copy/)
  healthy = true
  accept = false
  await assert.rejects(check(), /notification unconfirmed/)
  assert.equal(JSON.parse(saved).alerted, true)
  accept = true
  await check()
  await check()
  assert.equal(attempts.length, 4)
  assert.equal(accepted.length, 2)
  assert.match(accepted[1], /answering again/)
  assert.deepEqual(JSON.parse(saved), { fails: 0, alerted: false })
})
