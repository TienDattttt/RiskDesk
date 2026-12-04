import assert from 'node:assert/strict'
import test from 'node:test'
import {
  computeQuadrantSummary,
  computeTrendCallout,
  describeRiskTransition,
  resolveCompanySignal,
} from '../src/components/market/helpers.ts'

test('describeRiskTransition uses clear Vietnamese labels without ambiguous TB abbreviation', () => {
  const toMedium = describeRiskTransition('low', 'medium')
  assert.equal(toMedium.text, 'Thấp → Trung bình')
  assert.equal(toMedium.tone, 'worsen')

  const fromMedium = describeRiskTransition('medium', 'high')
  assert.equal(fromMedium.text, 'Trung bình → Cao')
  assert.equal(fromMedium.tone, 'upgrade')

  const unchangedMedium = describeRiskTransition('medium', 'medium')
  assert.equal(unchangedMedium.text, 'Giữ nguyên Trung bình')
  assert.equal(unchangedMedium.tone, 'same')

  const missing = describeRiskTransition(null, 'high')
  assert.equal(missing.text, '—')
  assert.equal(missing.tone, 'unknown')
})

test('computeQuadrantSummary and resolveCompanySignal fall back to risk_level when mlThreshold is null', () => {
  const companies = [
    { ticker: 'AAA', name: 'Co A', exchange: 'HOSE', ml_score: 0.45, risk_level: 'high', model_version: 'v1', altman_z: 0.8, altman_zone: 'distress' },
    { ticker: 'BBB', name: 'Co B', exchange: 'HNX', ml_score: 0.12, risk_level: 'low', model_version: 'v1', altman_z: 3.1, altman_zone: 'safe' },
    { ticker: 'CCC', name: 'Co C', exchange: 'HOSE', ml_score: 0.30, risk_level: 'high', model_version: 'v1', altman_z: 1.9, altman_zone: 'grey' },
    { ticker: 'DDD', name: 'Co D', exchange: 'HNX', ml_score: 0.08, risk_level: 'low', model_version: 'v1', altman_z: 0.9, altman_zone: 'distress' },
  ]

  const summary = computeQuadrantSummary(companies, null, 1.1, 2.6)
  assert.equal(summary.pairedTotal, 4)
  assert.equal(summary.counts.consensus_high, 1)
  assert.equal(summary.counts.consensus_safe, 1)
  assert.equal(summary.counts.grey, 1)
  assert.equal(summary.counts.z_warn, 1)
  assert.equal(summary.decisiveTotal, 3)

  assert.equal(resolveCompanySignal(companies[2], null, 1.1, 2.6).quadrant, 'grey')
  assert.equal(resolveCompanySignal(companies[0], 0.2, 1.1, 2.6).quadrant, 'consensus_high')
})

test('quadrant classification prioritizes risk_level over mlThreshold and falls back when risk_level is null', () => {
  const mediumDespiteHighScore = {
    ticker: 'MED',
    name: 'Medium Risk',
    exchange: 'HOSE',
    ml_score: 0.45,
    risk_level: 'medium',
    model_version: 'legacy-v1',
    altman_z: 0.9,
    altman_zone: 'distress',
  }
  const highDespiteLowScore = {
    ticker: 'HIGH',
    name: 'High Risk',
    exchange: 'HNX',
    ml_score: 0.25,
    risk_level: 'high',
    model_version: 'legacy-v1',
    altman_z: 3.0,
    altman_zone: 'safe',
  }
  const fallbackNoRiskLevel = {
    ticker: 'NULLRISK',
    name: 'Null Risk Level',
    exchange: 'HOSE',
    ml_score: 0.42,
    risk_level: null,
    model_version: 'v1',
    altman_z: 0.8,
    altman_zone: 'distress',
  }

  // With mlThreshold = 0.35, risk_level must govern so Quadrant never conflicts with Mức rủi ro
  assert.equal(resolveCompanySignal(mediumDespiteHighScore, 0.35, 1.1, 2.6).quadrant, 'z_warn')
  assert.equal(resolveCompanySignal(highDespiteLowScore, 0.35, 1.1, 2.6).quadrant, 'ml_early')
  // Only when risk_level is null should ml_score >= mlThreshold apply
  assert.equal(resolveCompanySignal(fallbackNoRiskLevel, 0.35, 1.1, 2.6).quadrant, 'consensus_high')
  assert.equal(resolveCompanySignal(fallbackNoRiskLevel, null, 1.1, 2.6).quadrant, null)

  const summary = computeQuadrantSummary(
    [mediumDespiteHighScore, highDespiteLowScore, fallbackNoRiskLevel],
    0.35,
    1.1,
    2.6,
  )
  assert.equal(summary.pairedTotal, 3)
  assert.equal(summary.counts.z_warn, 1)
  assert.equal(summary.counts.ml_early, 1)
  assert.equal(summary.counts.consensus_high, 1)
})

test('computeTrendCallout skips null gap years when finding peak and largest consecutive delta', () => {
  const callout = computeTrendCallout([
    { year: 2020, value: 10 },
    { year: 2021, value: null },
    { year: 2022, value: 18 },
    { year: 2023, value: 12 },
  ])
  assert.deepEqual(callout, {
    peakYear: 2022,
    peakValue: 18,
    maxDeltaYear: 2023,
    maxDeltaPreviousYear: 2022,
    maxDeltaPoints: -6,
  })
})
