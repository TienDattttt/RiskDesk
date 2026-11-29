import assert from 'node:assert/strict'
import test from 'node:test'
import { exposureRate, filterMatches, riskLevel, toCsv } from '../src/lib/risk.ts'
import { score } from '../src/lib/format.ts'

test('formatted model scores distinguish near-extremes from exact zero and one', () => {
  assert.equal(score(0), '0,0%')
  assert.equal(score(0.000025), '<0,1%')
  assert.equal(score(0.99999), '>99,9%')
  assert.equal(score(1), '100,0%')
})

test('risk bands match the backend threshold boundaries and preserve missing scores', () => {
  assert.equal(riskLevel(null, 0.2), null)
  assert.equal(riskLevel(0, null), null)
  assert.equal(riskLevel(0.099, 0.2), 'low')
  assert.equal(riskLevel(0.1, 0.2), 'medium')
  assert.equal(riskLevel(0.2, 0.2), 'high')
})

test('a year without observations creates a gap rather than a zero risk rate', () => {
  assert.equal(exposureRate(0, 0), null)
  assert.equal(exposureRate(0, 100), 0)
  assert.equal(exposureRate(25, 200), 12.5)
})

test('comparison handles boundaries, OR and missing features', () => {
  const company = { score: 0.2, features: { roa: 0 } }
  assert.equal(filterMatches(company, { score: { operator: 'gte', value: 0.2 } }, 'AND'), true)
  assert.equal(filterMatches(company, { equity: { operator: 'eq', value: 0 } }, 'AND'), false)
  assert.equal(filterMatches(company, { roa: { operator: 'lt', value: 0 }, score: { operator: 'between', value: [0.2, 0.3] } }, 'OR'), true)
})

test('CSV preserves quoting and prevents formula interpretation in text cells', () => {
  assert.equal(toCsv([['Công ty "A", B', '=1+2', 0, -2, null]]), '"Công ty ""A"", B","\'=1+2","0","-2",""')
})
