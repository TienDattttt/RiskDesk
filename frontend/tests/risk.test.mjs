import assert from 'node:assert/strict'
import test from 'node:test'
import {
  classifyQuadrant,
  classifyTransition,
  exposureRate,
  filterMatches,
  peerPositionTone,
  riskLevel,
  toCsv,
} from '../src/lib/risk.ts'
import {
  formatDistanceToThreshold,
  formatRatioWithUnit,
  formatSignedRatioDelta,
  metricLabel,
  score,
} from '../src/lib/format.ts'

test('formatted model scores distinguish near-extremes from exact zero and one', () => {
  assert.equal(score(0), '0,000')
  assert.equal(score(0.000025), '<0,001')
  assert.equal(score(0.99999), '>0,999')
  assert.equal(score(1), '1,000')
  assert.equal(metricLabel('missingindicator_debt_to_assets_lag1'), 'Thiếu dữ liệu: Nợ / Tổng tài sản (năm trước)')
})

test('risk bands match the backend threshold boundaries and preserve missing scores', () => {
  assert.equal(riskLevel(null, 0.2), null)
  assert.equal(riskLevel(0, null), null)
  assert.equal(riskLevel(Number.NaN, 0.2), null)
  assert.equal(riskLevel(0.2, Number.POSITIVE_INFINITY), null)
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

test('peerPositionTone reflects metric direction vs peer median', () => {
  assert.equal(peerPositionTone('debt_to_assets', 0.35, 0.5), 'favorable')
  assert.equal(peerPositionTone('debt_to_assets', 0.65, 0.5), 'unfavorable')
  assert.equal(peerPositionTone('current_ratio', 1.8, 1.2), 'favorable')
  assert.equal(peerPositionTone('current_ratio', 0.9, 1.2), 'unfavorable')
  assert.equal(peerPositionTone('roa', 0.05, 0.05), 'neutral')
  assert.equal(peerPositionTone('unknown_metric', 1, 2), 'neutral')
  assert.equal(peerPositionTone('roa', null, 0.05), 'neutral')
})

test('classifyQuadrant maps ML threshold and Altman Z zones accurately', () => {
  assert.equal(classifyQuadrant(0.3, 0.2, 0.8, 1.1, 2.6), 'consensus_high')
  assert.equal(classifyQuadrant(0.3, 0.2, 3.2, 1.1, 2.6), 'ml_early')
  assert.equal(classifyQuadrant(0.1, 0.2, 0.9, 1.1, 2.6), 'z_warn')
  assert.equal(classifyQuadrant(0.1, 0.2, 3.5, 1.1, 2.6), 'consensus_safe')
  assert.equal(classifyQuadrant(0.3, 0.2, 1.1, 1.1, 2.6), 'grey')
  assert.equal(classifyQuadrant(0.1, 0.2, 2.6, 1.1, 2.6), 'grey')
  assert.equal(classifyQuadrant(null, 0.2, 3.0, 1.1, 2.6), null)
})

test('classifyTransition identifies upgrades to high, improvements from high, and unchanged states', () => {
  assert.equal(classifyTransition('low', 'high'), 'upgraded_to_high')
  assert.equal(classifyTransition('medium', 'high'), 'upgraded_to_high')
  assert.equal(classifyTransition('low', 'medium'), 'worsened')
  assert.equal(classifyTransition('high', 'medium'), 'improved_from_high')
  assert.equal(classifyTransition('high', 'low'), 'improved_from_high')
  assert.equal(classifyTransition('medium', 'low'), 'improved')
  assert.equal(classifyTransition('medium', 'medium'), 'unchanged')
  assert.equal(classifyTransition(null, 'high'), null)
})

test('ratio and threshold distance formatters follow vi-VN conventions and math minus', () => {
  assert.equal(formatRatioWithUnit(0.425, '%'), '42,5%')
  assert.equal(formatRatioWithUnit(1.5, 'lần'), '1,5 lần')
  assert.equal(formatRatioWithUnit(null, '%'), '—')
  assert.equal(formatSignedRatioDelta(0.025, '%'), '+2,5 đpt')
  assert.equal(formatSignedRatioDelta(-0.025, '%'), '−2,5 đpt')
  assert.equal(formatSignedRatioDelta(-0.4, 'lần'), '−0,4 lần')
  assert.equal(formatSignedRatioDelta(null, 'lần'), '—')
  assert.equal(formatDistanceToThreshold(0.242, 0.2), 'Vượt ngưỡng 0,042 điểm')
  assert.equal(formatDistanceToThreshold(0.158, 0.2), 'Thấp hơn ngưỡng 0,042 điểm')
  assert.equal(formatDistanceToThreshold(0.2, 0.2), 'Đúng bằng ngưỡng cảnh báo')
})
