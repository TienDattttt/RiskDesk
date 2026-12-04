import type { Schema } from '../../lib/api.ts'
import { classifyTransition, type QuadrantKey, type RiskLevel } from '../../lib/risk.ts'

export type TrendRatePoint = {
  year: number
  value: number | null
  count?: number
  total?: number
}

export type TrendCallout = {
  peakYear: number
  peakValue: number
  maxDeltaYear: number | null
  maxDeltaPreviousYear: number | null
  maxDeltaPoints: number | null
}

export function computeTrendCallout(points: TrendRatePoint[]): TrendCallout | null {
  const valid = points.filter((p): p is TrendRatePoint & { value: number } => p.value != null && Number.isFinite(p.value))
  if (!valid.length) return null

  let peak = valid[0]
  for (const pt of valid) {
    if (pt.value > peak.value) peak = pt
  }

  let maxDeltaYear: number | null = null
  let maxDeltaPreviousYear: number | null = null
  let maxDeltaPoints: number | null = null

  for (let i = 1; i < points.length; i += 1) {
    const prev = points[i - 1]
    const curr = points[i]
    if (prev.value == null || curr.value == null) continue
    const diff = curr.value - prev.value
    if (maxDeltaPoints == null || Math.abs(diff) > Math.abs(maxDeltaPoints)) {
      maxDeltaPoints = diff
      maxDeltaYear = curr.year
      maxDeltaPreviousYear = prev.year
    }
  }

  return {
    peakYear: peak.year,
    peakValue: peak.value,
    maxDeltaYear,
    maxDeltaPreviousYear,
    maxDeltaPoints,
  }
}

export type QuadrantSummary = {
  pairedTotal: number
  decisiveTotal: number
  agreementCount: number
  contrastCount: number
  agreementRate: number | null
  counts: Record<QuadrantKey, number>
}

export function resolveQuadrant(
  company: Pick<Schema<'AnalyticsCompanyPoint'>, 'ml_score' | 'risk_level' | 'altman_z' | 'altman_zone'>,
  mlThreshold: number | null,
  zLow: number,
  zHigh: number,
): QuadrantKey | null {
  if (
    company.ml_score == null || company.altman_z == null
    || !Number.isFinite(company.ml_score) || !Number.isFinite(company.altman_z)
    || !Number.isFinite(zLow) || !Number.isFinite(zHigh)
  ) {
    return null
  }
  if (company.altman_z >= zLow && company.altman_z <= zHigh) return 'grey'
  let mlHigh: boolean
  if (company.risk_level != null) {
    mlHigh = company.risk_level === 'high'
  } else if (mlThreshold != null && Number.isFinite(mlThreshold)) {
    mlHigh = company.ml_score >= mlThreshold
  } else {
    return null
  }
  if (company.altman_z < zLow) return mlHigh ? 'consensus_high' : 'z_warn'
  return mlHigh ? 'ml_early' : 'consensus_safe'
}

export function computeQuadrantSummary(
  companies: Schema<'AnalyticsCompanyPoint'>[],
  mlThreshold: number | null,
  zLow: number,
  zHigh: number,
): QuadrantSummary {
  const counts: Record<QuadrantKey, number> = {
    consensus_high: 0,
    ml_early: 0,
    z_warn: 0,
    consensus_safe: 0,
    grey: 0,
  }
  let pairedTotal = 0

  for (const item of companies) {
    const key = resolveQuadrant(item, mlThreshold, zLow, zHigh)
    if (key != null) {
      pairedTotal += 1
      counts[key] += 1
    }
  }

  const agreementCount = counts.consensus_high + counts.consensus_safe
  const contrastCount = counts.ml_early + counts.z_warn
  const decisiveTotal = agreementCount + contrastCount
  const agreementRate = decisiveTotal > 0 ? (agreementCount / decisiveTotal) * 100 : null

  return {
    pairedTotal,
    decisiveTotal,
    agreementCount,
    contrastCount,
    agreementRate,
    counts,
  }
}

export type ReconciliationSignal = {
  quadrant: QuadrantKey | null
  label: string
  shortLabel: string
  tone: 'consensus-high' | 'consensus-safe' | 'contrast' | 'grey' | 'unknown'
}

export function resolveCompanySignal(
  company: Schema<'AnalyticsCompanyPoint'>,
  mlThreshold: number | null,
  zLow: number,
  zHigh: number,
): ReconciliationSignal {
  const quadrant = resolveQuadrant(company, mlThreshold, zLow, zHigh)

  switch (quadrant) {
    case 'consensus_high':
      return { quadrant, label: 'Đồng thuận · Cảnh báo', shortLabel: 'Đồng thuận', tone: 'consensus-high' }
    case 'consensus_safe':
      return { quadrant, label: 'Đồng thuận · An toàn', shortLabel: 'Đồng thuận', tone: 'consensus-safe' }
    case 'ml_early':
      return { quadrant, label: 'Trái chiều · ML cao', shortLabel: 'Trái chiều', tone: 'contrast' }
    case 'z_warn':
      return { quadrant, label: 'Trái chiều · Z″ thấp', shortLabel: 'Trái chiều', tone: 'contrast' }
    case 'grey':
      return { quadrant, label: 'Vùng xám Z″', shortLabel: 'Vùng xám', tone: 'grey' }
    default:
      return { quadrant: null, label: 'Chưa đối chiếu', shortLabel: '—', tone: 'unknown' }
  }
}

const SHORT_RISK_LABELS: Record<RiskLevel, string> = {
  low: 'Thấp',
  medium: 'Trung bình',
  high: 'Cao',
}

export function describeRiskTransition(
  fromLevel: RiskLevel | null | undefined,
  toLevel: RiskLevel | null | undefined,
): {
  text: string
  ariaLabel: string
  tone: 'upgrade' | 'worsen' | 'improve-high' | 'improve' | 'same' | 'unknown'
} {
  if (!fromLevel || !toLevel) {
    return { text: '—', ariaLabel: 'Chưa có thông tin chuyển bậc', tone: 'unknown' }
  }
  const kind = classifyTransition(fromLevel, toLevel)
  if (kind === 'unchanged') {
    const label = `Giữ nguyên ${SHORT_RISK_LABELS[toLevel]}`
    return { text: label, ariaLabel: label, tone: 'same' }
  }
  const text = `${SHORT_RISK_LABELS[fromLevel]} → ${SHORT_RISK_LABELS[toLevel]}`
  const ariaLabel = `Chuyển từ mức ${SHORT_RISK_LABELS[fromLevel]} sang ${SHORT_RISK_LABELS[toLevel]}`
  if (kind === 'upgraded_to_high') return { text, ariaLabel, tone: 'upgrade' }
  if (kind === 'worsened') return { text, ariaLabel, tone: 'worsen' }
  if (kind === 'improved_from_high') return { text, ariaLabel, tone: 'improve-high' }
  return { text, ariaLabel, tone: 'improve' }
}
