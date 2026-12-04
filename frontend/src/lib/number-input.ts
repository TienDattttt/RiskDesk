export type StrictViNumberOptions = {
  allowAccountingParens?: boolean
  maxAbs?: number
}

const STRICT_VI_NUMBER = /^[+-]?(?:\d+|[1-9]\d{0,2}(?:\.\d{3})+)(?:,\d+)?$/

export function parseStrictViNumber(raw: string, opts?: StrictViNumberOptions): number | null {
  const trimmed = raw.trim().replaceAll('\u2212', '-')
  if (!trimmed) return null

  let candidate = trimmed
  if (opts?.allowAccountingParens && /^\([^()]+\)$/.test(candidate)) {
    const inner = candidate.slice(1, -1).trim()
    if (!inner || /^[+-]/.test(inner)) return NaN
    candidate = '-' + inner
  }

  if (!STRICT_VI_NUMBER.test(candidate)) return NaN

  const normalized = candidate.replaceAll('.', '').replace(',', '.')
  const parsed = Number(normalized)
  if (!Number.isFinite(parsed)) return NaN
  if (opts?.maxAbs !== undefined && Math.abs(parsed) > opts.maxAbs) return NaN
  return parsed
}

export function parseRatioInputValue(metric: string, raw: string, unit: string): number | null {
  const parsed = parseStrictViNumber(raw, { allowAccountingParens: false })
  if (parsed === null || Number.isNaN(parsed)) return null
  if (unit === '%') {
    const text = String(parsed)
    const scaled = text.includes('e') || text.includes('E') ? parsed / 100 : Number(text + 'e-2')
    return Number.isFinite(scaled) ? scaled : null
  }
  return Number.isFinite(parsed) ? parsed : null
}
