// Run: node --test deploy/cloudflare/heartbeat/worker.test.mjs
import test from 'node:test'
import assert from 'node:assert/strict'
import { decide } from './worker.js'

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
