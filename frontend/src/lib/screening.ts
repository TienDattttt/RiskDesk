const multipleMetrics = new Set(['current_ratio', 'quick_ratio', 'revenue_to_assets'])

export const financialMetrics = [
  'debt_to_assets', 'equity_to_assets', 'current_ratio', 'quick_ratio', 'cash_to_assets', 'revenue_to_assets',
  'net_margin', 'roa', 'ebit_to_assets', 'interest_to_assets', 'cfo_to_liabilities', 'cfo_to_assets',
]

export function metricUnit(metric: string) {
  const base = metric.replace(/_lag1$/, '')
  if (multipleMetrics.has(base)) return 'lần'
  return base === 'score' || financialMetrics.includes(base) ? '%' : ''
}

export function parseFilterValue(metric: string, input: string) {
  const text = input.trim()
  if (!/^[+-]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$/.test(text)) return null
  const normalized = text.replace(',', '.')
  const value = Number(normalized + (metricUnit(metric) === '%' ? 'e-2' : ''))
  if (!Number.isFinite(value) || (metric === 'score' && (value < 0 || value > 1))) return null
  return value
}

export function formatFilterValue(metric: string, value: number) {
  const [significand, exponent = '0'] = String(Math.abs(value)).split('e')
  const [whole, fraction = ''] = significand.split('.')
  const digits = whole + fraction
  const position = whole.length + Number(exponent) + (metricUnit(metric) === '%' ? 2 : 0)
  const unsigned = position <= 0 ? '0,' + '0'.repeat(-position) + digits
    : position >= digits.length ? digits + '0'.repeat(position - digits.length)
    : digits.slice(0, position) + ',' + digits.slice(position)
  const decimal = unsigned.includes(',') ? unsigned.replace(/0+$/, '').replace(/,$/, '') : unsigned
  return (value < 0 ? '-' : '') + decimal.replace(/^0+(?=\d)/, '')
}
