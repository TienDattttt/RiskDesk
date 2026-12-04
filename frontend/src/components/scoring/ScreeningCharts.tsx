import { useState } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartDisclosure, DataTable, KpiStrip, Segmented, State, type KpiStripItem } from '@/components/common'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import type { Schema } from '@/lib/api'
import { count, percent, score as formatScore } from '@/lib/format'
import { exposureRate } from '@/lib/risk'

const axisTick = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }

export function medianOfScores(items: Schema<'ScreeningCompany'>[]): number | null {
  const valid = items
    .map(item => item.score)
    .filter((value): value is number => value != null && Number.isFinite(value))
    .sort((a, b) => a - b)
  if (!valid.length) return null
  const mid = Math.floor(valid.length / 2)
  return valid.length % 2 === 1 ? valid[mid] : (valid[mid - 1] + valid[mid]) / 2
}

export function summarizeCompanies(
  items: Schema<'ScreeningCompany'>[],
  threshold: number | null,
): Schema<'ScreeningSummary'> {
  const summary: Schema<'ScreeningSummary'> = { low: 0, medium: 0, high: 0, unscored: 0 }
  for (const item of items) {
    if (item.score == null || threshold == null) {
      summary.unscored += 1
    } else if (item.score >= threshold) {
      summary.high += 1
    } else if (item.score >= threshold / 2) {
      summary.medium += 1
    } else {
      summary.low += 1
    }
  }
  return summary
}

export function ScreeningSummaryStrip({
  summary,
  total,
  universeTotal,
  medianScore,
  threshold,
  isFiltered,
  year,
}: {
  summary: Schema<'ScreeningSummary'>
  total: number
  universeTotal: number | null
  medianScore: number | null
  threshold: number | null
  isFiltered: boolean
  year: number
}) {
  const scoredTotal = summary.low + summary.medium + summary.high
  const highRate = exposureRate(summary.high, scoredTotal)
  const shareOfUniverse = universeTotal != null && universeTotal > 0 ? (total / universeTotal) * 100 : null

  const lowPct = total > 0 ? (summary.low / total) * 100 : 0
  const medPct = total > 0 ? (summary.medium / total) * 100 : 0
  const highPct = total > 0 ? (summary.high / total) * 100 : 0
  const unscoredPct = total > 0 ? (summary.unscored / total) * 100 : 0
  const thresholdLabel = threshold != null ? formatScore(threshold) : null
  const halfLabel = threshold != null ? formatScore(threshold / 2) : null

  const kpiItems: KpiStripItem[] = [
    {
      key: 'matched',
      label: isFiltered ? 'Doanh nghiệp khớp điều kiện' : `Tổng doanh nghiệp năm ${year}`,
      value: count(total),
      detail: isFiltered && shareOfUniverse != null
        ? `${percent(shareOfUniverse)} tập đang xét (${count(universeTotal ?? total)} mã)`
        : `${count(scoredTotal)} đã chấm điểm`,
      tone: 'accent',
    },
    {
      key: 'high',
      label: thresholdLabel ? `Rủi ro cao (≥ ${thresholdLabel})` : 'Rủi ro cao (≥ ngưỡng)',
      value: count(summary.high),
      detail: highRate != null ? `${percent(highRate)} số mã có điểm` : 'Chưa có điểm',
      tone: 'high',
    },
    {
      key: 'medium-low',
      label: 'Theo dõi (TB) / Thấp',
      value: `${count(summary.medium)} / ${count(summary.low)}`,
      detail: summary.unscored > 0
        ? `${count(summary.unscored)} mã chưa chấm`
        : halfLabel && thresholdLabel
          ? `TB ${halfLabel}–<${thresholdLabel} · Thấp <${halfLabel}`
          : 'Đầy đủ điểm mô hình',
      tone: 'medium',
    },
    isFiltered ? {
      key: 'median',
      label: 'Điểm trung vị tập lọc',
      value: formatScore(medianScore),
      detail: thresholdLabel ? `Ngưỡng cảnh báo ${thresholdLabel} · ${count(scoredTotal)} mã có điểm` : `${count(scoredTotal)} mã có điểm`,
      tone: 'default',
    } : {
      key: 'exposure',
      label: 'Tỷ lệ vượt ngưỡng',
      value: percent(highRate),
      detail: thresholdLabel ? `Ngưỡng ${thresholdLabel} · ${count(scoredTotal)} mã có điểm` : `Trên ${count(scoredTotal)} mã có điểm`,
      tone: 'low',
    },
  ]

  return <div className="screening-summary-stack">
    <KpiStrip items={kpiItems} label="Tóm tắt tập kết quả sàng lọc" />
    {total > 0 && <div className="screening-band-panel">
      <div className="screening-band-head">
        <strong>
          Cơ cấu mức rủi ro tập {isFiltered ? 'lọc' : `năm ${year}`}
          {thresholdLabel ? <small className="muted"> · Ngưỡng {thresholdLabel}</small> : null}
        </strong>
        <ul className="screening-band-legend">
          <li><i className="legend-dot high" aria-hidden />Cao: <b>{count(summary.high)}</b> ({percent(highPct)})</li>
          <li><i className="legend-dot medium" aria-hidden />Trung bình: <b>{count(summary.medium)}</b> ({percent(medPct)})</li>
          <li><i className="legend-dot low" aria-hidden />Thấp: <b>{count(summary.low)}</b> ({percent(lowPct)})</li>
          {summary.unscored > 0 && <li><i className="legend-dot unscored" aria-hidden />Chưa chấm: <b>{count(summary.unscored)}</b> ({percent(unscoredPct)})</li>}
        </ul>
      </div>
      <div className="stack-bar" role="img" aria-label={`Cơ cấu: ${count(summary.high)} cao, ${count(summary.medium)} trung bình, ${count(summary.low)} thấp, ${count(summary.unscored)} chưa chấm`}>
        {summary.high > 0 && <span className="high" style={{ width: `${highPct}%` }} />}
        {summary.medium > 0 && <span className="medium" style={{ width: `${medPct}%` }} />}
        {summary.low > 0 && <span className="low" style={{ width: `${lowPct}%` }} />}
        {summary.unscored > 0 && <span className="unscored" style={{ width: `${unscoredPct}%` }} />}
      </div>
    </div>}
  </div>
}

type DistMode = 'bucket' | 'exchange'
type DistRow = { name: string; count: number; fill: string; high?: number; tierNote?: string; share?: number | null }

const SCORE_BUCKETS = [
  { key: '0.0-0.2', label: '0,0–0,2', min: 0, max: 0.2, inclusiveMax: false },
  { key: '0.2-0.4', label: '0,2–0,4', min: 0.2, max: 0.4, inclusiveMax: false },
  { key: '0.4-0.6', label: '0,4–0,6', min: 0.4, max: 0.6, inclusiveMax: false },
  { key: '0.6-0.8', label: '0,6–0,8', min: 0.6, max: 0.8, inclusiveMax: false },
  { key: '0.8-1.0', label: '0,8–1,0', min: 0.8, max: 1.0, inclusiveMax: true },
] as const

export function ScreeningDistributionChart({
  items,
  summary,
  threshold,
  isFiltered,
}: {
  items: Schema<'ScreeningCompany'>[]
  summary: Schema<'ScreeningSummary'>
  threshold: number | null
  isFiltered: boolean
}) {
  const [mode, setMode] = useState<DistMode>('bucket')
  const pointer = useChartPointer()
  const safeThreshold = threshold != null && Number.isFinite(threshold) ? threshold : null
  const half = safeThreshold != null ? safeThreshold / 2 : null

  if (isFiltered) {
    const scoredTotal = items.filter(item => item.score != null && Number.isFinite(item.score)).length
    const bucketRows: DistRow[] = SCORE_BUCKETS.map(bucket => {
      const matched = items.filter(item => {
        if (item.score == null || !Number.isFinite(item.score)) return false
        return bucket.inclusiveMax
          ? item.score >= bucket.min && item.score <= bucket.max
          : item.score >= bucket.min && item.score < bucket.max
      }).length
      let fill = 'var(--chart-line)'
      let tierNote: string | undefined
      if (safeThreshold != null && half != null) {
        if (bucket.min >= safeThreshold) {
          fill = 'var(--risk-high)'
          tierNote = 'Vùng Cao (≥ ngưỡng)'
        } else if (bucket.max <= half) {
          fill = 'var(--risk-low)'
          tierNote = 'Vùng Thấp'
        } else if (bucket.min >= half) {
          fill = 'var(--risk-medium)'
          tierNote = 'Vùng Trung bình'
        } else {
          fill = 'var(--chart-line)'
          tierNote = 'Gồm vùng Thấp & Trung bình'
        }
      }
      return {
        name: bucket.label,
        count: matched,
        fill,
        tierNote,
        share: exposureRate(matched, scoredTotal),
      }
    })

    const halfBin = half != null
      ? (SCORE_BUCKETS.find(b => b.inclusiveMax ? half >= b.min && half <= b.max : half >= b.min && half < b.max) ?? SCORE_BUCKETS.at(-1))
      : undefined
    const thresholdBin = safeThreshold != null
      ? (SCORE_BUCKETS.find(b => b.inclusiveMax ? safeThreshold >= b.min && safeThreshold <= b.max : safeThreshold >= b.min && safeThreshold < b.max) ?? SCORE_BUCKETS.at(-1))
      : undefined

    const exchangeMap = new Map<string, DistRow>()
    for (const item of items) {
      const existing = exchangeMap.get(item.exchange) ?? {
        name: item.exchange,
        count: 0,
        high: 0,
        fill: item.exchange === 'HOSE' ? 'var(--chart-line)' : 'var(--chart-blue)',
      }
      existing.count += 1
      if (item.score != null && safeThreshold != null && item.score >= safeThreshold) {
        existing.high = (existing.high ?? 0) + 1
      }
      exchangeMap.set(item.exchange, existing)
    }
    const exchangeRows: DistRow[] = [...exchangeMap.values()]
      .map(row => ({ ...row, share: exposureRate(row.count, items.length) }))
      .sort((a, b) => a.name.localeCompare(b.name))
    const activeRows: DistRow[] = mode === 'bucket' ? bucketRows : exchangeRows

    if (!items.length) return null

    const config: ChartConfig = { count: { label: 'Số doanh nghiệp', color: 'var(--chart-line)' } }

    return <div className="screening-dist-card">
      <div className="screening-dist-head">
        <div>
          <strong>Phân bố tập kết quả</strong>
          <small>
            {mode === 'bucket'
              ? `Số doanh nghiệp theo khoảng điểm dự báo (0–1)${safeThreshold != null ? ` · Ngưỡng ${formatScore(safeThreshold)}` : ''}`
              : 'Số doanh nghiệp khớp điều kiện theo sàn'}
          </small>
        </div>
        <Segmented
          label="Chiều phân bố tập lọc"
          value={mode}
          options={[
            { value: 'bucket', label: 'Theo khoảng điểm' },
            { value: 'exchange', label: 'Theo sàn' },
          ]}
          onChange={setMode}
        />
      </div>
      <ChartContainer {...pointer.containerProps} config={config} className="screening-dist-plot">
        <BarChart data={activeRows} margin={{ top: 8, right: 12, bottom: 2, left: 0 }} accessibilityLayer aria-label="Biểu đồ phân bố tập kết quả sàng lọc">
          <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
          <XAxis dataKey="name" tick={axisTick} tickLine={false} axisLine={false} tickMargin={6} />
          <YAxis tick={axisTick} tickLine={false} axisLine={false} allowDecimals={false} width={38} tickFormatter={v => count(Number(v))} />
          {mode === 'bucket' && halfBin && halfBin.label !== thresholdBin?.label && (
            <ReferenceLine x={halfBin.label} stroke="var(--risk-medium)" strokeDasharray="4 4" />
          )}
          {mode === 'bucket' && thresholdBin && (
            <ReferenceLine x={thresholdBin.label} stroke="var(--risk-high)" strokeDasharray="4 4" />
          )}
          <Tooltip
            trigger={pointer.trigger}
            cursor={{ fill: 'var(--chart-hover)' }}
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload as DistRow | undefined
              if (!active || !row) return null
              return <div className="chart-tooltip" role="status" aria-atomic="true">
                <strong>{row.name}</strong>
                <span><span>Số mã</span><b>{count(row.count)}{row.share != null ? ` (${percent(row.share)})` : ''}</b></span>
                {row.tierNote && <span><span>Phân vùng</span><b>{row.tierNote}</b></span>}
                {row.high != null && <span><span>Rủi ro cao</span><b>{count(row.high)}</b></span>}
              </div>
            }}
          />
          <Bar dataKey="count" name="Số doanh nghiệp" maxBarSize={42} radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {activeRows.map(row => <Cell key={row.name} fill={row.fill} />)}
          </Bar>
        </BarChart>
      </ChartContainer>
      <ChartDisclosure summary="Xem bảng phân bố tập lọc">
        <DataTable
          items={activeRows}
          rowKey={row => row.name}
          caption="Bảng phân bố tập kết quả sàng lọc"
          columns={[
            { key: 'name', label: mode === 'bucket' ? 'Khoảng điểm' : 'Sàn', cell: row => row.name },
            { key: 'count', label: 'Số doanh nghiệp', className: 'numeric', cell: row => count(row.count) },
            { key: 'share', label: 'Tỷ trọng', className: 'numeric', cell: row => percent(row.share) },
          ]}
        />
      </ChartDisclosure>
    </div>
  }

  // Ranking mode: use exact full-universe summary from backend B5
  const totalSummary = summary.low + summary.medium + summary.high + summary.unscored
  if (!totalSummary) return <State title="Chưa có dữ liệu phân bố rủi ro." />

  const bandRows = [
    { name: 'Thấp', count: summary.low, share: exposureRate(summary.low, totalSummary), fill: 'var(--risk-low)' },
    { name: 'Trung bình', count: summary.medium, share: exposureRate(summary.medium, totalSummary), fill: 'var(--risk-medium)' },
    { name: 'Cao', count: summary.high, share: exposureRate(summary.high, totalSummary), fill: 'var(--risk-high)' },
    ...(summary.unscored > 0 ? [{ name: 'Chưa chấm', count: summary.unscored, share: exposureRate(summary.unscored, totalSummary), fill: 'var(--line-strong)' }] : []),
  ]
  const config: ChartConfig = { count: { label: 'Số doanh nghiệp', color: 'var(--chart-line)' } }

  return <div className="screening-dist-card">
    <div className="screening-dist-head">
      <div>
        <strong>Phân bố mức rủi ro trên toàn tập xếp hạng</strong>
        <small>
          Tổng hợp toàn bộ {count(totalSummary)} doanh nghiệp khớp sàn/năm đã chọn
          {safeThreshold != null ? ` · Ngưỡng cảnh báo ${formatScore(safeThreshold)}` : ''}
        </small>
      </div>
    </div>
    <ChartContainer {...pointer.containerProps} config={config} className="screening-dist-plot">
      <BarChart data={bandRows} margin={{ top: 8, right: 12, bottom: 2, left: 0 }} accessibilityLayer aria-label="Phân bố mức rủi ro trên toàn tập xếp hạng">
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="name" tick={axisTick} tickLine={false} axisLine={false} tickMargin={6} />
        <YAxis tick={axisTick} tickLine={false} axisLine={false} allowDecimals={false} width={42} tickFormatter={v => count(Number(v))} />
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as typeof bandRows[number] | undefined
            if (!active || !row) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{row.name}</strong>
              <span><span>Số mã</span><b>{count(row.count)}</b></span>
              <span><span>Tỷ trọng</span><b>{percent(row.share)}</b></span>
            </div>
          }}
        />
        <Bar dataKey="count" name="Số doanh nghiệp" maxBarSize={48} radius={[4, 4, 0, 0]} isAnimationActive={false}>
          {bandRows.map(row => <Cell key={row.name} fill={row.fill} />)}
        </Bar>
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng phân bố mức rủi ro">
      <DataTable
        items={bandRows}
        rowKey={row => row.name}
        caption="Bảng phân bố mức rủi ro trên toàn tập xếp hạng"
        columns={[
          { key: 'name', label: 'Mức rủi ro', cell: row => row.name },
          { key: 'count', label: 'Số doanh nghiệp', className: 'numeric', cell: row => count(row.count) },
          { key: 'share', label: 'Tỷ trọng', className: 'numeric', cell: row => percent(row.share) },
        ]}
      />
    </ChartDisclosure>
  </div>
}
