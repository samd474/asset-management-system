// npm test
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { encode, PATTERNS, size, unsupported, widths } from './barcode.js'

test('pattern table is well formed', () => {
  assert.equal(PATTERNS.length, 107)
  PATTERNS.slice(0, 106).forEach(p => assert.equal([...p].reduce((a, b) => a + Number(b), 0), 11, p))
  assert.equal(new Set(PATTERNS).size, 107)
})

test('known check digit', () => {
  // Start B, P J J 1 2 3 C: (104 + 48 + 2*42 + 3*42 + 4*17 + 5*18 + 6*19 + 7*35) % 103 = 55
  assert.deepEqual(encode('PJJ123C'), [104, 48, 42, 42, 17, 18, 19, 35, 55, 106])
})

test('digit runs use code set C', () => {
  assert.equal(encode('12345678')[0], 105)
  assert.ok(size('12345678901234') < size('A2345678901234') + 1)
  assert.ok(encode('ABC123456').includes(99))
  assert.ok(!encode('AB12').includes(99))
})

test('rejects what scanners cannot hold', () => {
  assert.deepEqual(unsupported('Café\tX'), ['é', '\t'])
  assert.throws(() => encode('é'))
  assert.throws(() => encode(''))
})

test('bars and spaces alternate and end on a bar', () => {
  const w = widths('IT-000123')
  assert.equal(w.length % 2, 1)
})
