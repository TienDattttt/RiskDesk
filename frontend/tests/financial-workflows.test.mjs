import assert from 'node:assert/strict'
import test from 'node:test'
import { financialRatio, yearOverYear, comparisonTickers, sameScoreBasis } from '../src/lib/financial.ts'
import { formatFilterValue, parseFilterValue } from '../src/lib/screening.ts'

test('financial comparisons preserve zero and do not calculate growth from a loss or a missing period', () => {
  assert.equal(financialRatio(0, 100), 0)
  assert.equal(financialRatio(20, 0), null)
  assert.equal(financialRatio(null, 10), null)
  assert.equal(yearOverYear(0, 100), -1)
  assert.equal(yearOverYear(100, -20), null)
  assert.equal(yearOverYear(100, null), null)
})

test('comparison links deduplicate and bound the number of valid company codes', () => {
  assert.deepEqual(comparisonTickers(' fpt,HPG,FPT,?bad,VNM,VCB,MSN '), ['FPT', 'HPG', 'VNM', 'VCB'])
})

test('score comparisons disregard missing scores and check the basis of both observed scores', () => {
  const first = { ml_score: 0, model_version: 'a' }
  assert.equal(sameScoreBasis([first, { ml_score: null, model_version: null }]), true)
  assert.equal(sameScoreBasis([first, { ml_score: 0.2, model_version: 'a' }]), true)
  assert.equal(sameScoreBasis([first, { ml_score: 0.2, model_version: 'b' }]), false)
  assert.equal(sameScoreBasis([first, { ml_score: 0.2, model_version: null }]), false)
})

test('screening translates Vietnamese percentages and preserves raw saved view precision', () => {
  assert.equal(parseFilterValue('score', '20,5'), 0.205)
  assert.equal(parseFilterValue('roa_lag1', '-5,25'), -0.0525)
  assert.equal(parseFilterValue('current_ratio', '1,5'), 1.5)
  assert.equal(parseFilterValue('score', '101'), null)
  assert.equal(parseFilterValue('roa', '1e2'), null)
  assert.equal(parseFilterValue('roa', ''), null)
  assert.equal(parseFilterValue('score', formatFilterValue('score', 0.1981257097891893)), 0.1981257097891893)
})

test('imported ratios round-trip when the display value is a whole number', () => {
  assert.equal(formatFilterValue('cash_to_assets', 0.03), '3')
  assert.equal(parseFilterValue('cash_to_assets', formatFilterValue('cash_to_assets', 0.03)), 0.03)
  assert.equal(parseFilterValue('debt_to_assets_lag1', formatFilterValue('debt_to_assets_lag1', 0.5)), 0.5)
  assert.equal(parseFilterValue('current_ratio', formatFilterValue('current_ratio', 3)), 3)
})
