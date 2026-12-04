import type { Schema } from './api'

export type RiskLevel = NonNullable<Schema<'AnalyticsCompanyPoint'>['risk_level']>

export const riskLabels: Record<RiskLevel, string> = {
  low: 'Thấp',
  medium: 'Trung bình',
  high: 'Cao',
}

export function riskLevel(score: number | null, threshold: number | null): RiskLevel | null {
  if (score === null || threshold === null || !Number.isFinite(score) || !Number.isFinite(threshold)) return null
  if (score >= threshold) return 'high'
  return score >= threshold / 2 ? 'medium' : 'low'
}

export function exposureRate(highRiskCount: number, total: number) {
  return total === 0 ? null : (highRiskCount / total) * 100
}

export const METRIC_DIRECTION: Record<string, 'higher_better' | 'lower_better'> = {
  score: 'lower_better',
  debt_to_assets: 'lower_better',
  interest_to_assets: 'lower_better',
  equity_to_assets: 'higher_better',
  current_ratio: 'higher_better',
  quick_ratio: 'higher_better',
  cash_to_assets: 'higher_better',
  revenue_to_assets: 'higher_better',
  net_margin: 'higher_better',
  roa: 'higher_better',
  ebit_to_assets: 'higher_better',
  cfo_to_liabilities: 'higher_better',
  cfo_to_assets: 'higher_better',
}

export function peerPositionTone(
  metric: string,
  value: number | null | undefined,
  median: number | null | undefined,
): 'favorable' | 'unfavorable' | 'neutral' {
  const base = metric.replace(/_lag1$/, '')
  const direction = METRIC_DIRECTION[base]
  if (!direction || value == null || median == null || !Number.isFinite(value) || !Number.isFinite(median)) {
    return 'neutral'
  }
  if (value === median) return 'neutral'
  if (direction === 'higher_better') return value > median ? 'favorable' : 'unfavorable'
  return value < median ? 'favorable' : 'unfavorable'
}

export type QuadrantKey = 'consensus_high' | 'ml_early' | 'z_warn' | 'consensus_safe' | 'grey'

export function classifyQuadrant(
  mlScore: number | null,
  mlThreshold: number | null,
  altmanZ: number | null,
  zLow: number,
  zHigh: number,
): QuadrantKey | null {
  if (
    mlScore == null || mlThreshold == null || altmanZ == null
    || !Number.isFinite(mlScore) || !Number.isFinite(mlThreshold) || !Number.isFinite(altmanZ)
    || !Number.isFinite(zLow) || !Number.isFinite(zHigh)
  ) {
    return null
  }
  if (altmanZ >= zLow && altmanZ <= zHigh) return 'grey'
  const mlHigh = mlScore >= mlThreshold
  if (altmanZ < zLow) return mlHigh ? 'consensus_high' : 'z_warn'
  return mlHigh ? 'ml_early' : 'consensus_safe'
}

export function classifyTransition(
  fromLevel: RiskLevel | null,
  toLevel: RiskLevel | null,
): 'upgraded_to_high' | 'worsened' | 'improved_from_high' | 'improved' | 'unchanged' | null {
  if (fromLevel == null || toLevel == null) return null
  if (fromLevel === toLevel) return 'unchanged'
  if (fromLevel !== 'high' && toLevel === 'high') return 'upgraded_to_high'
  if (fromLevel === 'high' && toLevel !== 'high') return 'improved_from_high'
  return fromLevel === 'low' && toLevel === 'medium' ? 'worsened' : 'improved'
}

type Condition = Schema<'FilterCondition'>

export function filterMatches(
  company: { score: number | null; features: Record<string, number> },
  conditions: Record<string, Condition>,
  logic: 'AND' | 'OR',
) {
  const matches = Object.entries(conditions).map(([metric, { operator, value }]) => {
    const actual = metric === 'score' ? company.score : company.features[metric]
    if (actual === null || !Number.isFinite(actual)) return false
    if (operator === 'in') return Array.isArray(value) && value.includes(actual)
    if (operator === 'between') return Array.isArray(value) && actual >= value[0] && actual <= value[1]
    if (typeof value !== 'number') return false
    switch (operator) {
      case 'gt': return actual > value
      case 'gte': return actual >= value
      case 'lt': return actual < value
      case 'lte': return actual <= value
      case 'eq': return actual === value
    }
  })
  return logic === 'AND' ? matches.every(Boolean) : matches.some(Boolean)
}

export function toCsv(rows: (string | number | null)[][]) {
  return rows.map(row => row.map(cell => {
    const text = cell === null ? '' : String(cell)
    const safe = typeof cell === 'string' && /^[\s]*[=+\-@\t\r\n]/.test(text) ? "'" + text : text
    return '"' + safe.replaceAll('"', '""') + '"'
  }).join(',')).join('\r\n')
}
