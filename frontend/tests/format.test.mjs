import assert from 'node:assert/strict'
import test from 'node:test'
import {
  billions,
  count,
  date,
  deltaScore,
  number,
  percent,
  points,
  score,
  signed,
} from '../src/lib/format.ts'

test('formatters guard non-finite, NaN, and nullish values safely', () => {
  for (const bad of [null, undefined, Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY]) {
    assert.equal(count(bad), '—')
    assert.equal(percent(bad), '—')
    assert.equal(score(bad), '—')
    assert.equal(deltaScore(bad), '—')
    assert.equal(number(bad), '—')
    assert.equal(billions(bad), '—')
    assert.equal(signed(bad), '—')
    assert.equal(points(bad), '—')
  }
})

test('date formatter guards invalid date strings and returns em-dash', () => {
  assert.equal(date(null), '—')
  assert.equal(date(undefined), '—')
  assert.equal(date(''), '—')
  assert.equal(date('not-a-date'), '—')
  assert.notEqual(date('2025-03-15T10:30:00Z'), '—')
})

test('negative numbers use Unicode minus (−) and suppress -0,0 artifacts', () => {
  assert.equal(percent(-12.34), '−12,3%')
  assert.equal(percent(-0.01), '0,0%')
  assert.equal(percent(-0), '0,0%')
  assert.equal(number(-1.25), '−1,25')
  assert.equal(number(-0.00001), '0')
  assert.equal(billions(-2_500_000_000), '−2,5')
  assert.equal(billions(-1_000), '0')
  assert.equal(count(-1500), '−1.500')
  assert.equal(count(-0), '0')
  assert.equal(points(-0.01), '0,0 đpt')
  assert.equal(points(-2.4), '−2,4 đpt')
  assert.equal(points(2.4), '+2,4 đpt')
  assert.equal(signed(-0.00001), '0')
  assert.equal(signed(0), '0')
})

test('deltaScore uses +<0,001 / −<0,001 for tiny non-zero changes and Unicode minus for negative deltas', () => {
  assert.equal(deltaScore(0), '0,000')
  assert.equal(deltaScore(-0), '0,000')
  assert.equal(deltaScore(0.0002), '+<0,001')
  assert.equal(deltaScore(-0.0002), '−<0,001')
  assert.equal(deltaScore(0.042), '+0,042')
  assert.equal(deltaScore(-0.042), '−0,042')
  assert.equal(score(-0), '0,000')
})
