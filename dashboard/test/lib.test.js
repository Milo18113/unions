import { test } from 'node:test'
import assert from 'node:assert/strict'
import { decryptToken, encryptToken } from '../src/lib/crypto.js'
import { b64ToBytes } from '../src/lib/b64.js'
import { buildDescription, canInclude, dependentsOf, usedBy } from '../src/lib/unions.js'
import { changeSummary, nextRun } from '../src/lib/format.js'

test('token encryption matches the Python engine byte for byte', async () => {
  // Vector produced with Python's cryptography AESGCM (engine/unions.py format).
  const key = 'AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8='
  const iv = b64ToBytes('AAECAwQFBgcICQoL')
  const doc = await encryptToken('refresh-token-123', key, iv)
  assert.equal(doc.ct, 'NWewaaCWqjb5Lvzu38RJX7D9CIknwKDmv0UjTqY+ayyW')
  assert.equal(await decryptToken(doc, key), 'refresh-token-123')
})

test('description text matches the engine', () => {
  assert.equal(buildDescription(['Dark Techno', 'Melodic Techno']),
    "Auto-synced by Unions from Dark Techno + Melodic Techno. Don't add or remove songs here: changes are undone every hour.")
  const names = Array.from({ length: 20 }, (_, i) => `A very long playlist name number ${i}`)
  const d = buildDescription(names)
  assert.ok(d.length <= 300)
  assert.ok(d.includes('and 15 more'))
})

test('loop detection for unions of unions', () => {
  const unions = [
    { id: 'a', sources: [{ type: 'playlist', id: 'p' }] },
    { id: 'b', sources: [{ type: 'union', id: 'a' }] },
    { id: 'c', sources: [{ type: 'union', id: 'b' }] },
  ]
  assert.deepEqual([...dependentsOf(unions, 'a')].sort(), ['b', 'c'])
  assert.equal(canInclude(unions, 'a', 'c'), false) // c already includes a
  assert.equal(canInclude(unions, 'c', 'a'), true)
  assert.equal(canInclude(unions, null, 'c'), true) // new union
  assert.deepEqual(usedBy(unions, 'a').map((u) => u.id), ['b'])
})

test('next run is the next minute 07 (UTC)', () => {
  assert.equal(nextRun(new Date('2026-12-10T15:03:00Z')).toISOString(), '2026-12-10T15:07:00.000Z')
  assert.equal(nextRun(new Date('2026-12-10T15:07:00Z')).toISOString(), '2026-12-10T16:07:00.000Z')
})

test('change summaries', () => {
  assert.equal(changeSummary({ state: 'synced', added: 2, removed: 0 }), 'Added 2 songs')
  assert.equal(changeSummary({ state: 'synced', added: 1, restored: 1, removed: 0 }), 'Restored 1 song removed by hand')
  assert.equal(changeSummary({ state: 'synced', added: 0, removed: 1, undone: 1 }), 'Undid 1 song added by hand')
  assert.equal(changeSummary({ state: 'synced', added: 0, removed: 0 }), 'No changes')
})

test('playlists are listed once even if Spotify repeats one across pages', async () => {
  const { uniqueById } = await import('../src/lib/spotify.js')
  const a = { id: 'a', name: 'Dump' }
  const b = { id: 'b', name: 'Favoritos' }
  assert.deepEqual(uniqueById([a, b, { ...a }, null, { name: 'no id' }]).map((p) => p.id), ['a', 'b'])
})
