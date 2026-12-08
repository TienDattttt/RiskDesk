import { useMemo, useState } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { ChartDisclosure, DataTable, State } from '@/components/common'
import { resolveQuadrant } from '@/components/market/helpers'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import { useIsMobile } from '@/hooks/use-mobile'
import type { Schema } from '@/lib/api'
import {
  count,
  formatDistanceToThreshold,
  formatRatioWithUnit,
  metricLabel,
  number as formatNumber,
  percent,
  score as formatScore,
  signed,
} from '@/lib/format'
import {
  classifyTransition,
  exposureRate,
  peerPositionTone,
  riskLabels,
  riskLevel,
  type QuadrantKey,
  type RiskLevel,
} from '@/lib/risk'
import { cn } from '@/lib/utils'

const axisTick = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }
const axisProps = { tick: axisTick, tickLine: false, axisLine: false, tickMargin: 8 }
const chartMargin = { top: 14, right: 16, bottom: 4, left: 2 }
const guideCursor = { stroke: 'var(--chart-guide)', strokeDasharray: '4 4', strokeWidth: 1 }
const hoverDot = { r: 5, stroke: 'var(--surface)', strokeWidth: 2 }

const COMPANY_SERIES_COLORS = [
  'var(--chart-line)',
  'var(--chart-blue)',
  'var(--chart-amber)',
  'var(--risk-high)',
] as const

const QUADRANT_META: Array<{ key: QuadrantKey; label: string }> = [
  { key: 'consensus_high', label: 'Đồng thuận cảnh báo' },
  { key: 'ml_early', label: 'Điểm cao, Z″ an toàn' },
  { key: 'z_warn', label: 'Z″ cảnh báo, điểm dưới ngưỡng' },
  { key: 'consensus_safe', label: 'Đồng thuận chưa cảnh báo' },
  { key: 'grey', label: 'Vùng xám Z″' },
]

const QUADRANT_LABEL_MAP: Record<QuadrantKey, string> = {
  consensus_high: 'Đồng thuận cảnh báo',
  ml_early: 'Điểm cao, Z″ an toàn',
  z_warn: 'Z″ cảnh báo, điểm dưới ngưỡng',
  consensus_safe: 'Đồng thuận chưa cảnh báo',
  grey: 'Vùng xám Z″',
}

const RISK_LEVELS: RiskLevel[] = ['low', 'medium', 'high']

function LegendRow({ entries }: { entries: Array<{ label: string; color: string }> }) {
  return <ul className="series-legend">
    {entries.map(item => <li key={item.label}>
      <i aria-hidden="true" style={{ backgroundColor: item.color }} />{item.label}
    </li>)}
  </ul>
}

// 1) ScoreGaugeTrack
export type ScoreGaugeTrackProps = {
  score: number
  threshold: number
  tone?: 'vn' | 'bankruptcy'
  label?: string
  subtitle?: string
  showDetails?: boolean
}

export function ScoreGaugeTrack({
  score: rawScore,
  threshold: rawThreshold,
  tone = 'vn',
  label,
  subtitle,
  showDetails = true,
}: ScoreGaugeTrackProps) {
  const safeScore = Number.isFinite(rawScore) ? Math.max(0, Math.min(1, rawScore)) : 0
  const safeThreshold = Number.isFinite(rawThreshold) ? Math.max(0, Math.min(1, rawThreshold)) : 0.5
  const half = safeThreshold / 2
  const level = tone === 'vn' ? riskLevel(safeScore, safeThreshold) : null
  const distanceText = formatDistanceToThreshold(safeScore, safeThreshold)
  const heading = label ?? 'Điểm dự báo'
  const gaugeAria = `${heading}: ${formatScore(safeScore)} trên thang 0 đến 1, ngưỡng cảnh báo ${formatScore(safeThreshold)}, ${distanceText}`
    + (level ? `, mức rủi ro ${riskLabels[level]}` : '')

  return <div className={cn('score-gauge', tone === 'bankruptcy' && 'bankruptcy')}>
    <div className="score-gauge-head">
      <span>{heading}{subtitle ? <small> · {subtitle}</small> : null}</span>
      <strong title={String(rawScore)}>{formatScore(safeScore)} <small>/ 1</small></strong>
    </div>
    <div className="score-gauge-track" role="img" aria-label={gaugeAria}>
      {tone === 'vn' ? <>
        <span className="score-gauge-zone low" style={{ left: '0%', width: `${half * 100}%` }} aria-hidden="true" />
        <span className="score-gauge-zone medium" style={{ left: `${half * 100}%`, width: `${(safeThreshold - half) * 100}%` }} aria-hidden="true" />
        <span className="score-gauge-zone high" style={{ left: `${safeThreshold * 100}%`, width: `${(1 - safeThreshold) * 100}%` }} aria-hidden="true" />
        <span className="score-gauge-tick" style={{ left: `${half * 100}%` }} aria-hidden="true" />
      </> : <>
        <span className="score-gauge-zone low" style={{ left: '0%', width: `${safeThreshold * 100}%` }} aria-hidden="true" />
        <span className="score-gauge-zone high" style={{ left: `${safeThreshold * 100}%`, width: `${(1 - safeThreshold) * 100}%` }} aria-hidden="true" />
      </>}
      <span className="score-gauge-tick threshold" style={{ left: `${safeThreshold * 100}%` }} aria-hidden="true" />
      <span className="score-gauge-marker" style={{ left: `${safeScore * 100}%` }} aria-hidden="true" />
    </div>
    <div className="score-gauge-axis" aria-hidden="true">
      <span>0</span>
      <span>1</span>
    </div>
    <div className="score-gauge-legend" aria-hidden="true">
      {tone === 'vn' && (
        <span className="score-gauge-legend-item">
          <i className="score-gauge-swatch" />Nửa ngưỡng (Trung bình): {formatScore(half)}
        </span>
      )}
      <span className="score-gauge-legend-item">
        <i className="score-gauge-swatch threshold" />Ngưỡng: {formatScore(safeThreshold)}
      </span>
    </div>
    {showDetails && <p className="score-gauge-note">
      {distanceText}{level ? ` · Mức rủi ro ${riskLabels[level]}` : ''}.
    </p>}
  </div>
}

// 2) FactorDivergingChart
export type FactorContributionItem = {
  feature: string
  contribution: number
  label?: string
  value?: number | null
  formattedValue?: string
  unit?: string
}

export type FactorDivergingChartProps = {
  contributions: FactorContributionItem[]
  tone?: 'vn' | 'bankruptcy'
  initialLimit?: number
  explanationSpace?: 'log_odds' | 'output'
  ariaLabel?: string
  emptyTitle?: string
}

export function FactorDivergingChart({
  contributions,
  tone = 'vn',
  initialLimit = 8,
  explanationSpace,
  ariaLabel = 'Biểu đồ phân kỳ đóng góp các yếu tố vào điểm mô hình',
  emptyTitle = 'Chưa có đóng góp yếu tố khác 0.',
}: FactorDivergingChartProps) {
  const [showAll, setShowAll] = useState(false)
  const pointer = useChartPointer()
  const isMobile = useIsMobile()
  const sorted = contributions
    .filter(item => Number.isFinite(item.contribution) && item.contribution !== 0)
    .map(item => ({ ...item, displayLabel: item.label && !/_|^missingindicator_/i.test(item.label) ? item.label : metricLabel(item.feature) }))
    .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))

  if (!sorted.length) return <State title={emptyTitle} />

  const limit = Math.max(1, initialLimit)
  const shown = showAll ? sorted : sorted.slice(0, limit)
  const increaseColor = tone === 'bankruptcy' ? 'var(--bk-increase)' : 'var(--risk-high)'
  const decreaseColor = tone === 'bankruptcy' ? 'var(--bk-decrease)' : 'var(--risk-low)'
  const config: ChartConfig = {
    contribution: { label: 'Đóng góp', color: increaseColor },
  }

  return <>
    <LegendRow entries={[
      { label: 'Tăng điểm rủi ro', color: increaseColor },
      { label: 'Giảm điểm rủi ro', color: decreaseColor },
    ]} />
    <ChartContainer
      {...pointer.containerProps}
      config={config}
      className="factor-diverging-plot"
      style={{ height: Math.max(160, shown.length * 36 + 32) }}
    >
      <BarChart
        data={shown}
        layout="vertical"
        margin={{ top: 8, right: 20, bottom: 4, left: 4 }}
        accessibilityLayer
        aria-label={ariaLabel}
      >
        <CartesianGrid horizontal={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis
          type="number"
          {...axisProps}
          tickFormatter={value => signed(Number(value), formatNumber)}
        />
        <YAxis
          type="category"
          dataKey="displayLabel"
          width={isMobile ? 124 : 175}
          tickLine={false}
          axisLine={false}
          tick={{ fontFamily: 'var(--font-body)', fontSize: 11, fill: 'var(--text)' }}
          tickFormatter={value => {
            const text = String(value)
            return isMobile && text.length > 18 ? text.slice(0, 17) + '…' : text
          }}
        />
        <ReferenceLine x={0} stroke="var(--chart-guide)" />
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload }) => {
            const item = payload?.[0]?.payload as typeof shown[number] | undefined
            if (!active || !item) return null
            const inputValue = item.formattedValue
              ?? (item.value != null
                ? (item.unit ? formatRatioWithUnit(item.value, item.unit) : formatNumber(item.value))
                : null)
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{item.displayLabel}</strong>
              {inputValue != null && <span><span>Giá trị đầu vào</span><b>{inputValue}</b></span>}
              <span>
                <span>{item.contribution >= 0 ? 'Tăng điểm' : 'Giảm điểm'}</span>
                <b>{signed(item.contribution, formatNumber)}</b>
              </span>
            </div>
          }}
        />
        <Bar dataKey="contribution" maxBarSize={18} radius={[3, 3, 3, 3]} isAnimationActive={false}>
          {shown.map(item => <Cell
            key={item.feature}
            fill={item.contribution >= 0 ? increaseColor : decreaseColor}
          />)}
        </Bar>
      </BarChart>
    </ChartContainer>
    {sorted.length > limit && <button type="button" className="text-link" onClick={() => setShowAll(prev => !prev)}>
      {showAll ? 'Thu gọn yếu tố' : `Xem tất cả ${count(sorted.length)} yếu tố`}
    </button>}
    {explanationSpace && <p className="field-hint">
      {explanationSpace === 'log_odds'
        ? 'Đóng góp vào điểm dự báo trên thang log-odds (logarit tỷ số khả năng xảy ra so với không xảy ra dấu hiệu được dự báo). Giá trị dương làm tăng điểm, giá trị âm làm giảm điểm; các yếu tố được xếp theo độ lớn tác động. Đây không phải mức thay đổi xác suất.'
        : 'Đóng góp vào kết quả dự báo: giá trị dương làm tăng điểm, giá trị âm làm giảm điểm; các yếu tố được xếp theo độ lớn tác động.'}
    </p>}
    <ChartDisclosure summary="Xem bảng đóng góp chi tiết">
      <DataTable
        items={sorted}
        rowKey={item => item.feature}
        caption="Bảng đóng góp các yếu tố vào điểm mô hình"
        columns={[
          { key: 'feature', label: 'Chỉ tiêu', cell: item => item.displayLabel },
          { key: 'direction', label: 'Hướng', cell: item => item.contribution >= 0 ? 'Tăng điểm' : 'Giảm điểm' },
          { key: 'contribution', label: 'Đóng góp', className: 'numeric', cell: item => signed(item.contribution, formatNumber) },
        ]}
      />
    </ChartDisclosure>
  </>
}

// 3) RiskBandStackedTrend
export type RiskBandTrendRow = {
  year: number
  low: number
  medium: number
  high: number
  total?: number
}

export type RiskBandStackedTrendProps = {
  rows: RiskBandTrendRow[]
  mode?: 'percent' | 'count'
  selectedYear?: number
  ariaLabel?: string
  className?: string
}

export function RiskBandStackedTrend({
  rows,
  mode = 'percent',
  selectedYear,
  ariaLabel = 'Cơ cấu 3 mức rủi ro qua các năm tài chính',
  className,
}: RiskBandStackedTrendProps) {
  const pointer = useChartPointer()
  if (!rows.length) return <State title="Chưa có dữ liệu cơ cấu rủi ro theo năm." />

  const data = rows.map(row => {
    const computedTotal = row.total ?? (row.low + row.medium + row.high)
    const lowPct = exposureRate(row.low, computedTotal)
    const mediumPct = exposureRate(row.medium, computedTotal)
    const highPct = exposureRate(row.high, computedTotal)
    return {
      ...row,
      computedTotal,
      lowPct,
      mediumPct,
      highPct,
      lowPlot: mode === 'percent' ? lowPct : row.low,
      mediumPlot: mode === 'percent' ? mediumPct : row.medium,
      highPlot: mode === 'percent' ? highPct : row.high,
    }
  })

  const config: ChartConfig = {
    lowPlot: { label: 'Thấp', color: 'var(--risk-low)' },
    mediumPlot: { label: 'Trung bình', color: 'var(--risk-medium)' },
    highPlot: { label: 'Cao', color: 'var(--risk-high)' },
  }

  return <>
    <LegendRow entries={[
      { label: 'Thấp', color: 'var(--risk-low)' },
      { label: 'Trung bình', color: 'var(--risk-medium)' },
      { label: 'Cao', color: 'var(--risk-high)' },
    ]} />
    <ChartContainer {...pointer.containerProps} config={config} className={cn('stacked-trend-plot', className)}>
      <BarChart
        data={data}
        margin={chartMargin}
        accessibilityLayer
        aria-label={ariaLabel}
        aria-description="Dùng phím mũi tên trái và phải để xem từng năm."
      >
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" {...axisProps} minTickGap={14} />
        <YAxis
          {...axisProps}
          width={mode === 'percent' ? 46 : 44}
          domain={mode === 'percent' ? [0, 100] : [0, 'auto']}
          allowDecimals={false}
          tickFormatter={value => mode === 'percent' ? `${formatNumber(Number(value))}%` : count(Number(value))}
        />
        {selectedYear != null && <ReferenceLine x={selectedYear} stroke="var(--chart-guide)" strokeDasharray="4 4" />}
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as typeof data[number] | undefined
            if (!active || !row) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>Năm {row.year}</strong>
              <span>
                <span className="tooltip-metric"><i className="legend-dot high" aria-hidden="true" />Cao</span>
                <b>{count(row.high)} ({percent(row.highPct)})</b>
              </span>
              <span>
                <span className="tooltip-metric"><i className="legend-dot medium" aria-hidden="true" />Trung bình</span>
                <b>{count(row.medium)} ({percent(row.mediumPct)})</b>
              </span>
              <span>
                <span className="tooltip-metric"><i className="legend-dot low" aria-hidden="true" />Thấp</span>
                <b>{count(row.low)} ({percent(row.lowPct)})</b>
              </span>
              <small>Tổng: {count(row.computedTotal)} doanh nghiệp</small>
            </div>
          }}
        />
        <Bar dataKey="lowPlot" name="Thấp" stackId="risk" fill="var(--risk-low)" maxBarSize={36} isAnimationActive={false} />
        <Bar dataKey="mediumPlot" name="Trung bình" stackId="risk" fill="var(--risk-medium)" maxBarSize={36} isAnimationActive={false} />
        <Bar dataKey="highPlot" name="Cao" stackId="risk" fill="var(--risk-high)" radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} />
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng cơ cấu theo năm">
      <DataTable
        items={data}
        rowKey={row => row.year}
        caption="Bảng cơ cấu số lượng và tỷ trọng 3 mức rủi ro theo năm"
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: row => row.year },
          { key: 'low', label: 'Thấp', className: 'numeric', cell: row => `${count(row.low)} (${percent(row.lowPct)})` },
          { key: 'medium', label: 'Trung bình', className: 'numeric', cell: row => `${count(row.medium)} (${percent(row.mediumPct)})` },
          { key: 'high', label: 'Cao', className: 'numeric', cell: row => `${count(row.high)} (${percent(row.highPct)})` },
          { key: 'total', label: 'Tổng', className: 'numeric', cell: row => count(row.computedTotal) },
        ]}
      />
    </ChartDisclosure>
  </>
}

// 4) RiskMigrationMatrix
export type RiskMigrationCell = Schema<'TransitionCell'>

export type RiskMigrationMatrixProps = {
  year: number
  previousYear?: number
  cells: RiskMigrationCell[]
  summary?: {
    upgraded_to_high?: number
    improved_from_high?: number
    unchanged?: number
  }
  onSelectCell?: (fromLevel: RiskLevel, toLevel: RiskLevel) => void
}

export function RiskMigrationMatrix({
  year,
  previousYear = year - 1,
  cells,
  summary,
  onSelectCell,
}: RiskMigrationMatrixProps) {
  const cellMap = new Map<string, RiskMigrationCell>()
  for (const cell of cells) {
    cellMap.set(`${cell.from_level}->${cell.to_level}`, cell)
  }

  const computedUpgraded = summary?.upgraded_to_high ?? cells
    .filter(c => c.from_level !== 'high' && c.to_level === 'high')
    .reduce((acc, c) => acc + c.count, 0)
  const computedImproved = summary?.improved_from_high ?? cells
    .filter(c => c.from_level === 'high' && c.to_level !== 'high')
    .reduce((acc, c) => acc + c.count, 0)
  const computedUnchanged = summary?.unchanged ?? cells
    .filter(c => c.from_level === c.to_level)
    .reduce((acc, c) => acc + c.count, 0)

  return <div className="migration-wrap">
    <div className="migration-summary">
      <span>Tăng lên Cao: <strong>{count(computedUpgraded)}</strong></span>
      <span>Rời mức rủi ro cao: <strong>{count(computedImproved)}</strong></span>
      <span>Giữ nguyên bậc: <strong>{count(computedUnchanged)}</strong></span>
    </div>
    <div className="table-region" role="region" aria-label={`Ma trận chuyển dịch rủi ro ${previousYear} sang ${year}`} tabIndex={0}>
      <table className="migration-table">
        <caption className="sr-only">
          Ma trận chuyển dịch mức rủi ro từ năm {previousYear} sang năm {year}
        </caption>
        <thead>
          <tr>
            <th scope="col">{previousYear} \ {year}</th>
            {RISK_LEVELS.map(toLevel => <th key={toLevel} scope="col">{riskLabels[toLevel]}</th>)}
          </tr>
        </thead>
        <tbody>
          {RISK_LEVELS.map(fromLevel => <tr key={fromLevel}>
            <th scope="row">{riskLabels[fromLevel]}</th>
            {RISK_LEVELS.map(toLevel => {
              const cell = cellMap.get(`${fromLevel}->${toLevel}`) ?? {
                from_level: fromLevel,
                to_level: toLevel,
                count: 0,
                percent: 0,
              }
              const transition = classifyTransition(fromLevel, toLevel)
              const pct = Math.max(0, Math.min(100, cell.percent))
              const isUpgrade = transition === 'upgraded_to_high' || transition === 'worsened'
              const isImprove = transition === 'improved_from_high' || transition === 'improved'
              let bg: string | undefined
              if (cell.count > 0) {
                if (isUpgrade) {
                  bg = `color-mix(in srgb, var(--risk-high) ${Math.min(38, Math.max(8, Math.round(8 + pct * 0.6)))}%, var(--surface))`
                } else if (isImprove) {
                  bg = `color-mix(in srgb, var(--risk-low) ${Math.min(38, Math.max(8, Math.round(8 + pct * 0.6)))}%, var(--surface))`
                } else {
                  bg = `color-mix(in srgb, var(--accent) ${Math.min(16, Math.max(4, Math.round(4 + pct * 0.14)))}%, var(--surface))`
                }
              }
              const cellClass = cn('migration-cell', isUpgrade && 'upgrade', isImprove && 'improve')
              const cellLabel = `Từ ${riskLabels[fromLevel]} năm ${previousYear} sang ${riskLabels[toLevel]} năm ${year}: ${count(cell.count)} doanh nghiệp (${percent(cell.percent)})`

              return <td key={toLevel}>
                {onSelectCell ? <button
                  type="button"
                  className={cellClass}
                  style={bg ? { background: bg } : undefined}
                  disabled={cell.count === 0}
                  aria-label={cellLabel}
                  onClick={() => onSelectCell(fromLevel, toLevel)}
                >
                  <strong>{count(cell.count)}</strong>
                  <small>{percent(cell.percent)}</small>
                </button> : <div className={cellClass} style={bg ? { background: bg } : undefined} role="img" aria-label={cellLabel}>
                  <strong>{count(cell.count)}</strong>
                  <small>{percent(cell.percent)}</small>
                </div>}
              </td>
            })}
          </tr>)}
        </tbody>
      </table>
    </div>
  </div>
}

// 5) PeerPositionPlot
export type PeerPositionItem = {
  key: string
  label: string
  value: number | null
  percentile: number | null
  peerMedian?: number | null
  peerAverage?: number | null
  formattedValue: string
  formattedMedian?: string
  formattedAverage?: string
}

export type PeerPositionPlotProps = {
  ticker: string
  items: PeerPositionItem[]
  ariaLabel?: string
}

export function PeerPositionPlot({
  ticker,
  items,
  ariaLabel,
}: PeerPositionPlotProps) {
  if (!items.length) return <State title="Chưa có dữ liệu định vị so với nhóm đối chiếu." />

  return <>
    <LegendRow entries={[
      { label: 'Thuận lợi hơn P50', color: 'var(--risk-low)' },
      { label: 'Kém thuận lợi hơn P50', color: 'var(--risk-high)' },
      { label: 'Trung tính / ngang P50', color: 'var(--chart-blue)' },
      { label: 'Trung vị nhóm (P50)', color: 'var(--chart-guide)' },
    ]} />
    <ul className="peer-position-list" aria-label={ariaLabel ?? `Vị thế các chỉ số của ${ticker} so với nhóm đối chiếu`}>
      {items.map(item => {
        const tone = peerPositionTone(item.key, item.value, item.peerMedian)
        const pct = item.percentile != null && Number.isFinite(item.percentile)
          ? Math.max(0, Math.min(100, item.percentile))
          : null
        const trackLabel = pct != null
          ? `${item.label} của ${ticker}: ${item.formattedValue}, bách phân vị ${Math.round(pct)}%`
            + (item.formattedMedian ? `, trung vị nhóm ${item.formattedMedian}` : '')
          : `${item.label} của ${ticker}: ${item.formattedValue}, chưa có dữ liệu bách phân vị`

        return <li key={item.key} className="peer-position-row">
          <div className="peer-position-label">
            <span>{item.label}</span>
            {item.formattedMedian && <small>
              P50: {item.formattedMedian}{item.formattedAverage ? ` · Bình quân: ${item.formattedAverage}` : ''}
            </small>}
          </div>
          <div className="peer-position-track-wrap">
            <div className="peer-position-track" role="img" aria-label={trackLabel}>
              <span className="peer-position-median" aria-hidden="true" />
              {pct != null && <span className={cn('peer-position-dot', tone)} style={{ left: `${pct}%` }} aria-hidden="true" />}
            </div>
            <div className="peer-position-bounds" aria-hidden="true">
              <span>P0</span>
              <span>P50</span>
              <span>P100</span>
            </div>
          </div>
          <div className="peer-position-readout">
            <strong>{item.formattedValue}</strong>
            <small>{pct != null ? `P${Math.round(pct)}` : '—'}</small>
          </div>
        </li>
      })}
    </ul>
  </>
}

// 6) ScoreSparkline
export type SparklinePoint = Schema<'app__modules__screening__schemas__ScorePoint'>

export type ScoreSparklineProps = {
  points: SparklinePoint[]
  threshold?: number | null
  riskLevel?: RiskLevel | null
  ticker?: string
}

export function ScoreSparkline({
  points,
  threshold,
  riskLevel: level,
  ticker,
}: ScoreSparklineProps) {
  const sorted = [...points].sort((a, b) => a.year - b.year)
  const valid = sorted.filter((p): p is { year: number; score: number } => p.score != null && Number.isFinite(p.score))

  if (!valid.length) {
    return <span className="muted" title="Chưa có dữ liệu điểm">
      —
    </span>
  }

  const maxData = Math.max(...valid.map(p => p.score), threshold != null && Number.isFinite(threshold) ? threshold : 0)
  const maxVal = Math.min(1, Math.max(0.2, maxData * 1.15))
  const minVal = 0
  const span = Math.max(0.05, maxVal - minVal)
  const toX = (idx: number) => sorted.length <= 1 ? 38 : 4 + (idx / (sorted.length - 1)) * 68
  const toY = (val: number) => {
    const clamped = Math.max(minVal, Math.min(maxVal, val))
    return Number((20 - ((clamped - minVal) / span) * 16).toFixed(2))
  }

  const segments: Array<Array<{ x: number; y: number }>> = []
  let current: Array<{ x: number; y: number }> = []
  sorted.forEach((pt, idx) => {
    if (pt.score != null && Number.isFinite(pt.score)) {
      current.push({ x: Number(toX(idx).toFixed(2)), y: toY(pt.score) })
    } else if (current.length) {
      segments.push(current)
      current = []
    }
  })
  if (current.length) segments.push(current)

  const lastSegment = segments.at(-1)
  const lastPoint = lastSegment?.at(-1)
  const dotColor = level === 'high'
    ? 'var(--risk-high)'
    : level === 'medium'
      ? 'var(--risk-medium)'
      : level === 'low'
        ? 'var(--risk-low)'
        : 'var(--chart-line)'
  const summaryText = valid.map(p => `${p.year}: ${formatScore(p.score)}`).join(', ')
  const ariaLabel = `${ticker ? `Xu hướng điểm ${ticker}: ` : 'Xu hướng điểm: '}${summaryText}`
  const thresholdY = threshold != null && Number.isFinite(threshold) ? toY(threshold) : null

  return <span className="score-sparkline">
    <svg width={76} height={24} viewBox="0 0 76 24" role="img" aria-label={ariaLabel}>
      <title>{ariaLabel}</title>
      {thresholdY != null && <line
        x1={2}
        x2={74}
        y1={thresholdY}
        y2={thresholdY}
        stroke="var(--chart-guide)"
        strokeWidth={1}
        strokeDasharray="2 2"
      />}
      {segments.map((seg, segIdx) => seg.length >= 2
        ? <polyline
          key={segIdx}
          fill="none"
          stroke="var(--chart-line)"
          strokeWidth={1.6}
          strokeLinejoin="round"
          strokeLinecap="round"
          points={seg.map(pt => `${pt.x},${pt.y}`).join(' ')}
        />
        : <circle key={segIdx} cx={seg[0].x} cy={seg[0].y} r={1.8} fill="var(--chart-line)" />)}
      {lastPoint && <circle
        cx={lastPoint.x}
        cy={lastPoint.y}
        r={2.8}
        fill={dotColor}
        stroke="var(--surface)"
        strokeWidth={1}
      />}
    </svg>
  </span>
}

// 7) QuadrantScatter
export type QuadrantPoint = Pick<
  Schema<'AnalyticsCompanyPoint'>,
  'ticker' | 'name' | 'exchange' | 'ml_score' | 'risk_level' | 'altman_z' | 'altman_zone'
>

export type QuadrantScatterProps = {
  companies: QuadrantPoint[]
  mlThreshold: number | null
  zLow: number
  zHigh: number
  activeQuadrant?: QuadrantKey | null
  onSelectQuadrant?: (quadrant: QuadrantKey | null) => void
  onOpenCompany: (ticker: string) => void
}

export function QuadrantScatter({
  companies,
  mlThreshold,
  zLow,
  zHigh,
  activeQuadrant,
  onSelectQuadrant,
  onOpenCompany,
}: QuadrantScatterProps) {
  const [internalQuadrant, setInternalQuadrant] = useState<QuadrantKey | null>(null)
  const pointer = useChartPointer()
  const currentQuadrant = activeQuadrant !== undefined ? activeQuadrant : internalQuadrant
  const setQuadrant = (next: QuadrantKey | null) => {
    if (onSelectQuadrant) onSelectQuadrant(next)
    else setInternalQuadrant(next)
  }

  const points = useMemo(() => companies.flatMap(company => {
    if (company.ml_score == null || company.altman_z == null || !Number.isFinite(company.ml_score) || !Number.isFinite(company.altman_z)) {
      return []
    }
    return [{
      ...company,
      x: Math.asinh(company.altman_z),
      y: company.ml_score,
      quadrant: resolveQuadrant(company, mlThreshold, zLow, zHigh),
    }]
  }), [companies, mlThreshold, zLow, zHigh])

  const counts = useMemo(() => {
    const next: Record<QuadrantKey, number> = {
      consensus_high: 0,
      ml_early: 0,
      z_warn: 0,
      consensus_safe: 0,
      grey: 0,
    }
    for (const pt of points) {
      if (pt.quadrant) next[pt.quadrant] += 1
    }
    return next
  }, [points])

  const { minimum, maximum, ticks } = useMemo(() => {
    const positions = points.map(point => point.x)
    const minVal = Math.min(0, Math.asinh(zLow), ...positions)
    const maxVal = Math.max(Math.asinh(zHigh), ...positions)
    const tickList = [...new Set([-100, -10, -2, 0, zLow, zHigh, 10, 100, 1000])]
      .map(value => Math.asinh(value))
      .filter(value => value >= minVal && value <= maxVal)
    return { minimum: minVal, maximum: maxVal, ticks: tickList }
  }, [points, zLow, zHigh])

  const exchanges = useMemo(() => [...new Set(points.map(item => item.exchange))].sort(), [points])
  const sortedTable = useMemo(() => [...points].sort((a, b) => (b.ml_score ?? -1) - (a.ml_score ?? -1)), [points])
  const filteredTable = useMemo(
    () => (currentQuadrant ? sortedTable.filter(p => p.quadrant === currentQuadrant) : sortedTable),
    [sortedTable, currentQuadrant],
  )
  const hasQuadrants = points.some(p => p.quadrant != null)

  if (!points.length) return <State title="Chưa có doanh nghiệp đủ cả điểm ML và Altman Z″." />

  const exchangeColors: Record<string, string> = {
    HOSE: 'var(--chart-line)',
    HNX: 'var(--chart-blue)',
  }

  return <>
    {hasQuadrants && <div className="quadrant-chips" role="group" aria-label="Lọc theo vùng đối chiếu">
      <button
        type="button"
        className="filter-chip"
        aria-pressed={currentQuadrant === null}
        onClick={() => setQuadrant(null)}
      >
        Tất cả ({count(points.length)})
      </button>
      {QUADRANT_META.map(meta => <button
        key={meta.key}
        type="button"
        className="filter-chip"
        aria-pressed={currentQuadrant === meta.key}
        onClick={() => setQuadrant(currentQuadrant === meta.key ? null : meta.key)}
      >
        {meta.label} ({count(counts[meta.key])})
      </button>)}
    </div>}
    <LegendRow entries={exchanges.map(name => ({ label: name, color: exchangeColors[name] ?? 'var(--chart-amber)' }))} />
    <ChartContainer {...pointer.containerProps} config={{}} className="quadrant-plot">
      <ScatterChart margin={chartMargin} accessibilityLayer aria-label="Đối chiếu điểm dự báo ML và Altman Z″ theo vùng">
        <CartesianGrid stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis
          type="number"
          dataKey="x"
          name="Altman Z″"
          {...axisProps}
          domain={[minimum, maximum]}
          ticks={ticks}
          tickFormatter={value => formatNumber(Math.round(Math.sinh(Number(value)) * 100) / 100)}
        />
        <YAxis
          type="number"
          dataKey="y"
          name="Điểm dự báo"
          {...axisProps}
          width={52}
          tickFormatter={value => formatScore(Number(value))}
          domain={[0, 1]}
        />
        {mlThreshold != null && <ReferenceArea
          x1={minimum}
          x2={Math.asinh(zLow)}
          y1={mlThreshold}
          y2={1}
          fill="var(--risk-high)"
          fillOpacity={0.06}
        />}
        <ReferenceLine x={Math.asinh(zLow)} stroke="var(--risk-high)" strokeDasharray="4 4" />
        <ReferenceLine x={Math.asinh(zHigh)} stroke="var(--risk-low)" strokeDasharray="4 4" />
        {mlThreshold != null && <ReferenceLine y={mlThreshold} stroke="var(--risk-high)" strokeDasharray="4 4" />}
        <Tooltip
          trigger={pointer.trigger}
          cursor={guideCursor}
          content={({ active, payload }) => {
            const point = payload?.[0]?.payload as typeof points[number] | undefined
            if (!active || !point) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{point.ticker} · {point.exchange}</strong>
              <span><span>Điểm dự báo</span><b>{formatScore(point.ml_score)}</b></span>
              <span><span>Altman Z″</span><b>{formatNumber(point.altman_z)}</b></span>
              {point.quadrant && <small>{QUADRANT_LABEL_MAP[point.quadrant]}</small>}
            </div>
          }}
        />
        {exchanges.map(name => {
          const group = points.filter(item => item.exchange === name)
          const activeGroup = currentQuadrant ? group.filter(item => item.quadrant === currentQuadrant) : group
          const dimmedGroup = currentQuadrant ? group.filter(item => item.quadrant !== currentQuadrant) : []
          const fill = exchangeColors[name] ?? 'var(--chart-amber)'
          return [
            dimmedGroup.length > 0 && <Scatter
              key={`${name}-dimmed`}
              name={`${name} (khác vùng)`}
              data={dimmedGroup}
              fill={fill}
              fillOpacity={0.22}
              stroke="var(--surface)"
              strokeWidth={0.5}
              isAnimationActive={false}
              cursor="pointer"
              onClick={point => {
                const company = point.payload as typeof points[number] | undefined
                if (company?.ticker) onOpenCompany(company.ticker)
              }}
            />,
            activeGroup.length > 0 && <Scatter
              key={name}
              name={name}
              data={activeGroup}
              fill={fill}
              fillOpacity={0.72}
              stroke="var(--surface)"
              strokeWidth={0.5}
              isAnimationActive={false}
              cursor="pointer"
              onClick={point => {
                const company = point.payload as typeof points[number] | undefined
                if (company?.ticker) onOpenCompany(company.ticker)
              }}
            />,
          ]
        })}
      </ScatterChart>
    </ChartContainer>
    <p className="field-hint">
      Trục ngang (Altman Z″) dùng thang asinh, một phép biến đổi giúp thu gọn các giá trị cực lớn và giữ rõ vùng tham chiếu {formatNumber(zLow)}–{formatNumber(zHigh)} khi có giá trị âm sâu hoặc rất lớn.
    </p>
    <ChartDisclosure summary="Xem bảng đối chiếu ML và Altman Z″">
      <DataTable
        items={filteredTable}
        rowKey={item => item.ticker}
        caption="Danh sách doanh nghiệp đối chiếu điểm ML và Altman Z″"
        columns={[
          {
            key: 'ticker',
            label: 'Mã',
            cell: item => <button type="button" className="text-link mono" onClick={() => onOpenCompany(item.ticker)}>{item.ticker}</button>,
          },
          { key: 'name', label: 'Doanh nghiệp', cell: item => <span className="wrap-cell">{item.name}</span> },
          { key: 'exchange', label: 'Sàn', cell: item => <span className="exchange">{item.exchange}</span> },
          { key: 'ml_score', label: 'Điểm ML', className: 'numeric', cell: item => formatScore(item.ml_score) },
          { key: 'altman_z', label: 'Altman Z″', className: 'numeric', cell: item => formatNumber(item.altman_z) },
          { key: 'quadrant', label: 'Phân vùng', cell: item => item.quadrant ? QUADRANT_LABEL_MAP[item.quadrant] : '—' },
        ]}
      />
    </ChartDisclosure>
  </>
}

// 8) MultiCompanyTrendChart
export type MultiCompanySeries = {
  ticker: string
  name?: string
  points: Array<{ year: number; value: number | null }>
}

export type MultiCompanyTrendChartProps = {
  series: MultiCompanySeries[]
  metricLabel: string
  formatValue: (value: number | null) => string
  formatTick?: (value: number) => string
  reference?: { value: number; label?: string }
  selectedYear?: number
  ariaLabel?: string
}

type MultiTrendRow = { year: number } & Record<string, number | null>

export function MultiCompanyTrendChart({
  series,
  metricLabel: metricTitle,
  formatValue,
  formatTick,
  reference,
  selectedYear,
  ariaLabel,
}: MultiCompanyTrendChartProps) {
  const pointer = useChartPointer()
  const activeSeries = series.slice(0, COMPANY_SERIES_COLORS.length)
  const rawYears = activeSeries.flatMap(item => item.points.map(point => point.year)).filter(Number.isInteger)

  if (!activeSeries.length || !rawYears.length) {
    return <State title="Chưa có dữ liệu nhiều năm để so sánh." />
  }

  const hasData = activeSeries.some(item => item.points.some(point => point.value != null && Number.isFinite(point.value)))
  if (!hasData) {
    return <State title="Chưa có dữ liệu cho chỉ tiêu này." />
  }

  const minYear = Math.min(...rawYears)
  const maxYear = Math.max(...rawYears)
  const years = Array.from({ length: maxYear - minYear + 1 }, (_, i) => minYear + i)

  const bySeriesYear = activeSeries.map(item => new Map(item.points.map(point => [point.year, point.value])))
  const chartData: MultiTrendRow[] = years.map(year => {
    const row: MultiTrendRow = { year }
    activeSeries.forEach((_, idx) => {
      row[`s_${idx}`] = bySeriesYear[idx].get(year) ?? null
    })
    return row
  })

  const config: ChartConfig = Object.fromEntries(
    activeSeries.map((item, idx) => [`s_${idx}`, { label: item.ticker, color: COMPANY_SERIES_COLORS[idx] }]),
  )

  return <>
    <LegendRow entries={activeSeries.map((item, idx) => ({
      label: item.name && item.name !== item.ticker ? `${item.ticker} · ${item.name}` : item.ticker,
      color: COMPANY_SERIES_COLORS[idx],
    }))} />
    <ChartContainer {...pointer.containerProps} config={config} className="multi-trend-plot">
      <LineChart
        data={chartData}
        margin={chartMargin}
        accessibilityLayer
        aria-label={ariaLabel ?? `So sánh ${metricTitle} qua các năm`}
        aria-description="Dùng phím mũi tên trái và phải để xem từng năm."
      >
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" {...axisProps} minTickGap={14} />
        <YAxis
          {...axisProps}
          width={70}
          tickFormatter={value => formatTick ? formatTick(Number(value)) : formatValue(Number(value))}
        />
        {selectedYear != null && <ReferenceLine x={selectedYear} stroke="var(--chart-guide)" strokeDasharray="4 4" />}
        {reference != null && <ReferenceLine y={reference.value} stroke="var(--risk-high)" strokeDasharray="5 4" />}
        <Tooltip
          trigger={pointer.trigger}
          filterNull={false}
          cursor={guideCursor}
          content={({ active, payload }) => {
            const row = payload?.[0]?.payload as MultiTrendRow | undefined
            if (!active || !row) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>Năm {row.year}</strong>
              {activeSeries.map((item, idx) => <span key={item.ticker}>
                <span className="tooltip-metric">
                  <i className="legend-dot" style={{ backgroundColor: COMPANY_SERIES_COLORS[idx] }} aria-hidden="true" />
                  {item.ticker}
                </span>
                <b>{formatValue(row[`s_${idx}`] ?? null)}</b>
              </span>)}
              {reference?.label && <small>{reference.label}: {formatValue(reference.value)}</small>}
            </div>
          }}
        />
        {activeSeries.map((item, idx) => {
          const color = COMPANY_SERIES_COLORS[idx]
          return <Line
            key={item.ticker}
            type="linear"
            dataKey={`s_${idx}`}
            name={item.ticker}
            stroke={color}
            strokeWidth={2.4}
            connectNulls={false}
            dot={{ r: 2.5, fill: color }}
            activeDot={{ ...hoverDot, fill: color }}
            isAnimationActive={false}
          />
        })}
      </LineChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng so sánh theo năm">
      <DataTable
        items={[...chartData].reverse()}
        rowKey={row => row.year}
        caption={`Bảng đối chiếu ${metricTitle} theo năm`}
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: row => row.year },
          ...activeSeries.map((item, idx) => ({
            key: item.ticker,
            label: item.ticker,
            className: 'numeric',
            cell: (row: MultiTrendRow) => formatValue(row[`s_${idx}`] ?? null),
          })),
        ]}
      />
    </ChartDisclosure>
  </>
}
