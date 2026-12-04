import type { RiskLevel } from '@/lib/risk'
import { describeRiskTransition } from './helpers'

export function TransitionBadge({
  fromLevel,
  toLevel,
}: {
  fromLevel: RiskLevel | null | undefined
  toLevel: RiskLevel | null | undefined
}) {
  const info = describeRiskTransition(fromLevel, toLevel)
  if (info.tone === 'unknown') return <span className="muted">—</span>
  return (
    <span className={'transition-pill transition-pill--' + info.tone} aria-label={info.ariaLabel}>
      {info.text}
    </span>
  )
}
