import { Panel } from '@/components/common'
import { RiskFactors } from '@/components/risk-factors'
import type { Schema } from '@/lib/api'
import { metricLabel, number } from '@/lib/format'
import { metricUnit } from '@/lib/screening'

const statementRatioLabels: Record<string, string> = {
  debt_to_assets: 'Tổng nợ phải trả / Tổng tài sản',
  cash_to_assets: 'Tiền và tương đương tiền / Tổng tài sản',
  revenue_to_assets: 'Doanh thu thuần / Tổng tài sản',
  cfo_to_liabilities: 'Dòng tiền kinh doanh / Tổng nợ phải trả',
  ebit_to_assets: 'EBIT / Tổng tài sản',
}

export function scoringMetricLabel(key: string): string {
  if (key.endsWith('_lag1')) return scoringMetricLabel(key.slice(0, -5)) + ' (năm liền trước)'
  return statementRatioLabels[key] ?? metricLabel(key)
}

export function ScoringResult({ result, company, features }: {
  result: Schema<'ScoringResponse'>
  company?: Schema<'CompanyScoringResponse'>
  features?: Schema<'StatementScoringResponse'>['features']
}) {
  const year = company ? company.forecast_year - 1 : null
  const currentFeatures = Object.keys(features ?? {}).filter(key => !key.endsWith('_lag1'))
  const missing = Object.values(features ?? {}).filter(value => value == null).length
  const alert = result.prediction
    ? { label: 'Điểm đạt ngưỡng cảnh báo', tone: 'high' }
    : { label: 'Điểm dưới ngưỡng cảnh báo', tone: 'low' }

  function ratio(key: string) {
    const value = features?.[key]
    if (value == null) return '—'
    const unit = metricUnit(key)
    const display = number(unit === '%' ? value * 100 : value)
    return display + (unit === '%' ? '%' : unit ? ' ' + unit : '')
  }

  return <Panel title={company ? 'Dự báo năm tài chính ' + company.forecast_year : 'Kết quả chấm điểm'}>
    <div className="form-stack">
      <div className="risk-readout">
        <div>
          <strong>{number(result.score)}</strong>
          <span className={'risk-badge ' + alert.tone}>
            {alert.label}
          </span>
        </div>
        <p>Điểm mô hình trên thang 0–1 · Ngưỡng {number(result.threshold_used)} · Phiên bản {result.model_version}</p>
        {company && <p>Mô hình nhận diện tín hiệu EBIT thấp hơn chi phí lãi vay trong hai năm liên tiếp.
          Mẫu huấn luyện là doanh nghiệp phi tài chính niêm yết tại Việt Nam. Với doanh nghiệp ngoài mẫu, điểm mang tính tham khảo.</p>}
        {company && <p>Năm {year}, EBIT {company.current_interest_shortfall
          ? 'thấp hơn chi phí lãi vay.'
          : 'đủ bù chi phí lãi vay, nên điều kiện thiếu hụt kéo dài qua hai năm chưa thỏa.'}</p>}
        {features && <p>{currentFeatures.length * 2 - missing}/{currentFeatures.length * 2} tỷ số tính được.
          {missing > 0 && ' Các tỷ số thiếu được xử lý trong mô hình.'}</p>}
      </div>
      {features && <details className="research-disclosure">
        <summary>Xem tỷ số tính từ báo cáo</summary>
        <table className="scoring-review">
          <thead><tr><th scope="col">Tỷ số</th><th scope="col">{year}</th><th scope="col">{year && year - 1}</th></tr></thead>
          <tbody>{currentFeatures.map(key => <tr key={key}>
            <th scope="row">{scoringMetricLabel(key)}</th><td>{ratio(key)}</td><td>{ratio(key + '_lag1')}</td>
          </tr>)}</tbody>
        </table>
      </details>}
      {!!result.feature_contributions?.length && <details className="research-disclosure">
        <summary>Yếu tố ảnh hưởng đến điểm</summary>
        <RiskFactors contributions={result.feature_contributions} />
      </details>}
    </div>
  </Panel>
}
