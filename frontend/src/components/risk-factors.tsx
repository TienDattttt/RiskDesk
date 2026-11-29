import { State } from '@/components/common'
import type { Schema } from '@/lib/api'
import { metricLabel } from '@/lib/format'

export function RiskFactors({ contributions }: { contributions: Schema<'Contribution'>[] }) {
  if (!contributions.some(item => item.contribution !== 0)) return <State title="Chưa có diễn giải cho dự báo này." />
  return <div className="risk-factors">
    {([['Làm tăng điểm rủi ro', 'negative', 1], ['Làm giảm điểm rủi ro', 'positive', -1]] as const).map(([label, tone, direction]) => {
      const items = contributions.filter(item => direction * item.contribution > 0)
        .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution)).slice(0, 4)
      return items.length > 0 && <div key={tone}><h3 className={tone}>{label}</h3>
        <ul>{items.map(item => <li key={item.feature}>{metricLabel(item.feature)}</li>)}</ul>
      </div>
    })}
  </div>
}
