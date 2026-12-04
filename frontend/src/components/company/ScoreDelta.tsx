import { ArrowDown, ArrowUp } from '@phosphor-icons/react'
import { deltaScore } from '@/lib/format'

export function ScoreDelta({ value, showSmallNote = false }: { value: number | null | undefined; showSmallNote?: boolean }) {
  if (value == null || !Number.isFinite(value)) return <span className="muted">—</span>
  if (value !== 0 && Math.abs(value) < 0.0005) {
    const tone = value < 0 ? 'positive' : 'negative'
    return <span className={'delta ' + tone}>
      {value > 0 ? <ArrowUp size={12} weight="bold" aria-hidden /> : <ArrowDown size={12} weight="bold" aria-hidden />}
      {showSmallNote ? 'Dưới 0,001' : (value > 0 ? '+<0,001' : '−<0,001')}
    </span>
  }
  const tone = value < 0 ? 'positive' : value > 0 ? 'negative' : 'muted'
  return <span className={'delta ' + tone}>
    {value > 0 ? <ArrowUp size={12} weight="bold" aria-hidden /> : value < 0 ? <ArrowDown size={12} weight="bold" aria-hidden /> : null}
    {deltaScore(value)}
  </span>
}
