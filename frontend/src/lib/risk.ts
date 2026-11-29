export type RiskLevel = 'low' | 'medium' | 'high'

export const riskLabels: Record<RiskLevel, string> = {
  low: 'Thấp',
  medium: 'Trung bình',
  high: 'Cao',
}

export function riskLevel(score: number | null, threshold: number | null): RiskLevel | null {
  if (score === null || threshold === null) return null
  if (score >= threshold) return 'high'
  return score >= threshold / 2 ? 'medium' : 'low'
}

export function exposureRate(highRiskCount: number, total: number) {
  return total === 0 ? null : (highRiskCount / total) * 100
}

type Condition = { operator: 'gt' | 'gte' | 'lt' | 'lte' | 'eq' | 'between' | 'in'; value: number | number[] }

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
