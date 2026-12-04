import { useId } from 'react'
import { Area, AreaChart, CartesianGrid, ReferenceLine, Tooltip, XAxis, YAxis, usePlotArea, type ActiveDotProps } from 'recharts'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import { count, percent } from '@/lib/format'
import { ChartDisclosure, DataTable } from './common'
import { ChartContainer, type ChartConfig } from './ui/chart'

export type Point = { year: number; value: number | null; count?: number; total?: number }
const chartConfig: ChartConfig = { value: { label: 'Tỷ lệ', color: 'var(--chart-line)' } }
const axisTick = { fontSize: 10, fontFamily: 'var(--font-mono)', fill: 'var(--faint)' }

function HistoryActiveDot({ cx, cy }: Partial<Pick<ActiveDotProps, 'cx' | 'cy'>>) {
  const plot = usePlotArea()
  if (cx == null || cy == null) return null

  return <g className="chart-active-dot" aria-hidden="true">
    {plot && <line className="chart-value-guide" x1={plot.x} y1={cy} x2={cx} y2={cy} />}
    <circle className="chart-point-halo" cx={cx} cy={cy} r={9} />
    <circle className="chart-point-core" cx={cx} cy={cy} r={5} />
  </g>
}

export function HistoryChart({ points, label, valueLabel = 'Tỷ lệ', format = percent, reference }: {
  points: Point[]; label: string; valueLabel?: string; format?: (value: number | null) => string; reference?: number;
}) {
  const id = 'area-' + useId().replaceAll(/[^\w-]/g, '')
  const pointer = useChartPointer()
  const sanitized = points.map(point => ({
    ...point,
    value: point.value != null && Number.isFinite(point.value) ? point.value : null,
  }))
  const values = sanitized.flatMap(point => point.value === null ? [] : [point.value])
  const safeReference = reference !== undefined && Number.isFinite(reference) ? reference : undefined
  const isPercent = format === percent
  const max = Math.max(0, ...values, safeReference != null ? safeReference * 1.15 : 0)
  const min = Math.min(0, ...values)
  const step = max <= 1 ? 0.25 : max <= 20 ? 5 : max <= 50 ? 10 : 20
  const ceiling = isPercent ? Math.max(step, Math.ceil(max / step) * step) : max || (min === 0 ? 1 : 0)
  const ticks = isPercent && min === 0 && ceiling / step <= 10
    ? Array.from({ length: Math.floor(ceiling / step) + 1 }, (_, index) => index * step) : undefined
  const latest = sanitized.filter(point => point.value !== null).at(-1)?.year
  const hasCounts = sanitized.some(point => point.total != null && point.total > 0)

  return <>
    <ChartContainer {...pointer.containerProps} config={chartConfig} className="trend-chart">
      <AreaChart data={sanitized} accessibilityLayer aria-label={label}
        aria-description="Dùng phím mũi tên trái và phải để xem từng năm."
        margin={{ top: 13, left: 0, right: 17, bottom: 0 }}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--chart-line)" stopOpacity={0.17} />
            <stop offset="100%" stopColor="var(--chart-line)" stopOpacity={0.025} />
          </linearGradient>
        </defs>
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" tickLine={false} axisLine={false} tick={axisTick} tickMargin={10} minTickGap={15} />
        <YAxis domain={[min, ceiling]} ticks={ticks} tickCount={5} tickLine={false} axisLine={false} tick={axisTick} width={isPercent ? 48 : 66} tickMargin={8} tickFormatter={value => format(value).replace(',0%', '%')} />
        {min < 0 && <ReferenceLine y={0} stroke="var(--chart-guide)" />}
        {safeReference !== undefined && <ReferenceLine
          y={safeReference}
          stroke="var(--risk-medium)"
          strokeDasharray="5 4"
          label={{ value: 'Ngưỡng ' + format(safeReference), position: 'insideTopRight', fill: 'var(--risk-medium)', fontSize: 10, fontFamily: 'var(--font-mono)' }}
        />}
        <Tooltip trigger={pointer.trigger} filterNull={false} animationDuration={100} animationEasing="ease-out" position={{ y: 4 }}
          cursor={{ className: 'chart-year-guide', stroke: 'var(--chart-line)' }} content={({ active, payload }) => {
          const point = payload?.[0]?.payload as Point | undefined
          if (!active || !point) return null
          return <div className="chart-tooltip history-tooltip" role="status" aria-atomic="true">
            <strong>Năm {point.year}</strong>
            <span><span className="history-tooltip-metric"><i className="legend-dot" aria-hidden />{valueLabel}</span><b>{format(point.value)}</b></span>
            {point.total ? <small>{count(point.count ?? 0)} / {count(point.total)} doanh nghiệp</small> : null}
          </div>
        }} />
        <Area type="linear" dataKey="value" name={valueLabel} stroke="var(--chart-line)" strokeWidth={2.4} fill={'url(#' + id + ')'} isAnimationActive={false}
          dot={props => {
            if (props.payload.year !== latest || !Number.isFinite(props.cx) || !Number.isFinite(props.cy)) return <g key={props.index} />
            return <circle key={props.index} cx={props.cx} cy={props.cy} r={4.4} fill="var(--chart-line)" stroke="var(--surface)" strokeWidth={2} />
          }}
          activeDot={<HistoryActiveDot />} />
      </AreaChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng số liệu theo năm">
      <DataTable
        items={[...sanitized].reverse()}
        rowKey={item => item.year}
        caption={label}
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: item => item.year },
          { key: 'value', label: valueLabel, className: 'numeric', cell: item => format(item.value) },
          ...(hasCounts ? [{
            key: 'count',
            label: 'Số doanh nghiệp',
            className: 'numeric',
            cell: (item: Point) => item.total ? `${count(item.count ?? 0)} / ${count(item.total)}` : '—',
          }] : []),
        ]}
      />
    </ChartDisclosure>
  </>
}

export {
  FactorDivergingChart,
  MultiCompanyTrendChart,
  PeerPositionPlot,
  QuadrantScatter,
  RiskBandStackedTrend,
  RiskMigrationMatrix,
  ScoreGaugeTrack,
  ScoreSparkline,
  type FactorContributionItem,
  type FactorDivergingChartProps,
  type MultiCompanySeries,
  type MultiCompanyTrendChartProps,
  type PeerPositionItem,
  type PeerPositionPlotProps,
  type QuadrantPoint,
  type QuadrantScatterProps,
  type RiskBandStackedTrendProps,
  type RiskBandTrendRow,
  type RiskMigrationCell,
  type RiskMigrationMatrixProps,
  type ScoreGaugeTrackProps,
  type ScoreSparklineProps,
  type SparklinePoint,
} from './storytelling-charts'
