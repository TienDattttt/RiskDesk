import { ArrowsLeftRight, DownloadSimple, FunnelSimple, TrendDown, TrendUp } from '@phosphor-icons/react'
import { Panel, RiskBadge } from '@/components/common'
import { FactorDivergingChart, ScoreGaugeTrack } from '@/components/charts'
import { Button } from '@/components/ui/button'
import type { Schema } from '@/lib/api'
import {
  deltaScore,
  downloadBlob,
  formatDistanceToThreshold,
  formatRatioWithUnit,
  formatSignedRatioDelta,
  metricLabel,
  number,
  score,
} from '@/lib/format'
import { METRIC_DIRECTION, riskLabels, riskLevel, toCsv } from '@/lib/risk'
import { metricUnit } from '@/lib/screening'

const statementRatioLabels: Record<string, string> = {
  debt_to_assets: 'Tổng nợ phải trả / Tổng tài sản',
  cash_to_assets: 'Tiền và tương đương tiền / Tổng tài sản',
  revenue_to_assets: 'Doanh thu thuần / Tổng tài sản',
  cfo_to_liabilities: 'Dòng tiền kinh doanh / Tổng nợ phải trả',
  ebit_to_assets: 'Lợi nhuận trước lãi vay và thuế / Tổng tài sản',
}

export function scoringMetricLabel(key: string): string {
  if (key.endsWith('_lag1')) return scoringMetricLabel(key.slice(0, -5)) + ' (năm liền trước)'
  return statementRatioLabels[key] ?? metricLabel(key)
}

function classifyRatioChange(key: string, current: number | null | undefined, previous: number | null | undefined) {
  if (current == null || previous == null || !Number.isFinite(current) || !Number.isFinite(previous)) {
    return { delta: null as number | null, tone: 'neutral' as const, sharp: false }
  }
  const delta = current - previous
  if (Math.abs(delta) < 1e-12) return { delta: 0, tone: 'neutral' as const, sharp: false }
  const direction = METRIC_DIRECTION[key]
  if (!direction) return { delta, tone: 'neutral' as const, sharp: false }
  const deteriorated = direction === 'higher_better' ? delta < 0 : delta > 0
  const unit = metricUnit(key)
  const sharp = unit === '%' ? Math.abs(delta) >= 0.05 : Math.abs(delta) >= 0.25
  return { delta, tone: deteriorated ? 'deteriorated' as const : 'improved' as const, sharp }
}

export function ScoringResult({
  result,
  company,
  features,
  stale = false,
  previousScore = null,
  scenarioCompared = false,
  onCompareScenario,
  onClearScenario,
}: {
  result: Schema<'ScoringResponse'>
  company?: Schema<'CompanyScoringResponse'>
  features?: Record<string, number | null>
  stale?: boolean
  previousScore?: number | null
  scenarioCompared?: boolean
  onCompareScenario?: () => void
  onClearScenario?: () => void
}) {
  const year = company ? company.forecast_year - 1 : null
  const featureEntries = Object.keys(features ?? {})
  const totalFeatures = featureEntries.length
  const currentFeatures = featureEntries.filter(key => !key.endsWith('_lag1'))
  const hasLag = featureEntries.some(key => key.endsWith('_lag1'))
  const missing = Object.values(features ?? {}).filter(value => value == null).length
  const level = riskLevel(result.score, result.threshold_used)
  const scenarioDelta = previousScore != null && scenarioCompared ? result.score - previousScore : null
  const scenarioTone = scenarioDelta == null
    ? 'muted'
    : scenarioDelta < 0
      ? 'positive'
      : scenarioDelta > 0
        ? 'negative'
        : 'muted'

  function exportCsv() {
    const rows: (string | number | null)[][] = [
      ['Mục', 'Giá trị', 'Ghi chú'],
      ['Năm dự báo', company?.forecast_year ?? '', company ? `Số liệu năm ${year}` : 'Chấm điểm tỷ số'],
      ['Điểm mô hình (0–1)', score(result.score), level ? riskLabels[level] : ''],
      ['Ngưỡng cảnh báo', score(result.threshold_used), formatDistanceToThreshold(result.score, result.threshold_used)],
      ['Phiên bản mô hình', result.model_version, 'Chưa hiệu chuẩn xác suất vỡ nợ'],
    ]
    if (company) {
      rows.push([
        `Thiếu hụt EBIT < lãi vay năm ${year}`,
        company.current_interest_shortfall ? 'Có' : 'Không',
        'Đối chiếu điều kiện kế toán trên năm gần nhất',
      ])
    }
    if (currentFeatures.length) {
      rows.push([])
      rows.push(['Tỷ số tài chính', year ? String(year) : 'Kỳ t', hasLag ? (year ? String(year - 1) : 'Kỳ t−1') : '', 'Biến động (t vs t−1)'])
      for (const key of currentFeatures) {
        const unit = metricUnit(key)
        const cur = features?.[key] ?? null
        const prev = features?.[key + '_lag1'] ?? null
        const change = classifyRatioChange(key, cur, prev)
        rows.push([
          scoringMetricLabel(key),
          formatRatioWithUnit(cur, unit),
          hasLag ? formatRatioWithUnit(prev, unit) : '',
          hasLag ? formatSignedRatioDelta(change.delta, unit) : '',
        ])
      }
    }
    if (result.feature_contributions?.length) {
      rows.push([])
      rows.push(['Yếu tố đóng góp (log-odds)', 'Hướng tác động', 'Đóng góp'])
      for (const item of [...result.feature_contributions].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))) {
        rows.push([
          scoringMetricLabel(item.feature),
          item.contribution >= 0 ? 'Tăng rủi ro' : 'Giảm rủi ro',
          number(item.contribution),
        ])
      }
    }
    downloadBlob(
      new Blob(['\uFEFF' + toCsv(rows)], { type: 'text/csv;charset=utf-8' }),
      `ket-qua-du-bao-${company?.forecast_year ?? 'model'}.csv`,
    )
  }

  return <Panel
    title={company ? `Kết quả dự báo năm tài chính ${company.forecast_year}` : 'Kết quả chấm điểm'}
    description={`Phiên bản mô hình ${result.model_version}`}
    action={<RiskBadge level={level} />}
  >
    <div className="form-stack">
      {stale && <div className="scoring-stale-banner" role="status">
        Số liệu đầu vào vừa thay đổi. Kết quả bên dưới thuộc lần chấm điểm trước; bấm <strong>Xem dự báo</strong> để tính lại kịch bản mới.
      </div>}

      <ScoreGaugeTrack
        score={result.score}
        threshold={result.threshold_used}
        tone="vn"
        label={company ? `Điểm kiệt quệ năm ${company.forecast_year}` : 'Điểm mô hình'}
        subtitle={result.prediction ? 'Vượt ngưỡng cảnh báo' : level === 'medium' ? 'Vùng theo dõi' : 'Dưới ngưỡng'}
      />

      {previousScore != null && <div className="scoring-scenario-bar">
        <div>
          <span>{scenarioCompared ? 'So sánh với kịch bản trước' : 'Đang giữ mốc kịch bản trước'}</span>
          {scenarioCompared && scenarioDelta != null ? (
            <strong>
              {score(previousScore)} → {score(result.score)}{' '}
              <span className={scenarioTone}>({deltaScore(scenarioDelta)})</span>
            </strong>
          ) : (
            <strong>{score(previousScore)} · Chỉnh sửa số liệu và bấm Xem dự báo để đối chiếu</strong>
          )}
        </div>
        {onClearScenario && <Button type="button" variant="ghost" className="desk-button" onClick={onClearScenario}>
          Bỏ mốc so sánh
        </Button>}
      </div>}

      <div className="risk-readout">
        {company && <p>
          <strong>Năm {year}:</strong> EBIT {company.current_interest_shortfall
            ? 'thấp hơn chi phí lãi vay (đã phát sinh tín hiệu thiếu hụt ở kỳ hiện tại).'
            : 'đủ bù chi phí lãi vay, nên điều kiện thiếu hụt kéo dài 2 năm liên tiếp chưa thỏa tại kỳ này.'}
        </p>}
        {features && <p className="muted">
          {`${totalFeatures - missing}/${totalFeatures} tỷ số ${hasLag ? 'tính được' : 'hợp lệ'}.`}
          {missing > 0 && ' Các tỷ số thiếu được xử lý theo quy ước mô hình.'}
        </p>}
      </div>

      <div className="scoring-boundary-box">
        <strong>Lưu ý ranh giới mô hình (HOSE/HNX)</strong>
        <span>
          Điểm mô hình trên thang 0–1 là tín hiệu từ số liệu kế toán quá khứ (nhận diện doanh nghiệp có lợi nhuận trước lãi vay và thuế — EBIT — thấp hơn chi phí lãi vay trong 2 năm liên tiếp),
          chưa hiệu chuẩn thành xác suất vỡ nợ thực tế và không phải khuyến nghị đầu tư. Mẫu huấn luyện là doanh nghiệp phi tài chính niêm yết tại Việt Nam.
        </span>
      </div>

      {!!result.feature_contributions?.length && <>
        <h3 className="scoring-section-title">Yếu tố đóng góp vào điểm mô hình</h3>
        <FactorDivergingChart
          contributions={result.feature_contributions.map(item => {
            const rawVal = features?.[item.feature] ?? null
            const unit = metricUnit(item.feature)
            return {
              feature: item.feature,
              contribution: item.contribution,
              label: scoringMetricLabel(item.feature),
              value: rawVal,
              unit,
              formattedValue: rawVal != null ? formatRatioWithUnit(rawVal, unit) : undefined,
            }
          })}
          tone="vn"
          initialLimit={8}
          explanationSpace="log_odds"
        />
      </>}

      {features && currentFeatures.length > 0 && <>
        <h3 className="scoring-section-title">Tỷ số tài chính &amp; biến động giữa 2 kỳ</h3>
        <div className="table-region" role="region" aria-label="Bảng tỷ số tài chính và biến động" tabIndex={0}>
          <table className="scoring-review">
            <caption className="sr-only">Bảng tỷ số tài chính và biến động giữa 2 kỳ</caption>
            <thead>
              <tr>
                <th scope="col">Tỷ số</th>
                <th scope="col" className="numeric">{year ?? 'Kỳ t'}</th>
                {hasLag && <th scope="col" className="numeric">{year ? year - 1 : 'Kỳ t−1'}</th>}
                {hasLag && <th scope="col" className="numeric">Biến động (t vs t−1)</th>}
              </tr>
            </thead>
            <tbody>
              {currentFeatures.map(key => {
                const unit = metricUnit(key)
                const cur = features[key]
                const prev = features[key + '_lag1']
                const change = classifyRatioChange(key, cur, prev)
                return <tr key={key}>
                  <th scope="row">{scoringMetricLabel(key)}</th>
                  <td className="numeric">{formatRatioWithUnit(cur, unit)}</td>
                  {hasLag && <td className="numeric">{formatRatioWithUnit(prev, unit)}</td>}
                  {hasLag && <td className="numeric">
                    {change.delta == null ? <span className="muted">—</span> : <span className={'scoring-delta-badge ' + change.tone}>
                      {change.tone === 'deteriorated' && <TrendDown size={13} weight="bold" aria-hidden />}
                      {change.tone === 'improved' && <TrendUp size={13} weight="bold" aria-hidden />}
                      {formatSignedRatioDelta(change.delta, unit)}
                      {change.sharp && change.tone === 'deteriorated' && ' · Xấu đi mạnh'}
                    </span>}
                  </td>}
                </tr>
              })}
            </tbody>
          </table>
        </div>
      </>}

      <div className="inline-actions wrap">
        <Button type="button" variant="outline" className="desk-button" onClick={exportCsv}>
          <DownloadSimple size={16} /> Tải CSV kết quả &amp; tỷ số
        </Button>
        {onCompareScenario && <Button type="button" variant="outline" className="desk-button" onClick={onCompareScenario}>
          <ArrowsLeftRight size={16} /> So sánh kịch bản mới
        </Button>}
        <a className="text-link" href="#/screening">
          <FunnelSimple size={16} /> Xem doanh nghiệp niêm yết trên Sàng lọc
        </a>
      </div>
    </div>
  </Panel>
}
