import { Bar, BarChart, CartesianGrid, Tooltip, XAxis, YAxis } from 'recharts'
import { ChartDisclosure, DataTable, State } from '@/components/common'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import type { Schema } from '@/lib/api'
import { count, number as formatNumber } from '@/lib/format'
import { extractModelMetrics } from './helpers'

const SERIES_COLORS = [
  'var(--chart-line)',
  'var(--chart-blue)',
  'var(--chart-amber)',
  'var(--risk-high)',
] as const

const METRIC_SPECS = [
  { key: 'ap', label: 'AP' },
  { key: 'rocAuc', label: 'ROC-AUC' },
  { key: 'precision', label: 'Precision' },
  { key: 'recall', label: 'Recall' },
  { key: 'f2', label: 'F2' },
] as const

const axisTick = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }

export function ModelMetricsChart({ versions, familyLabel }: {
  versions: Schema<'ModelVersionSummary'>[]
  familyLabel: string
}) {
  const pointer = useChartPointer()
  const compared = versions.slice(0, 4)

  const extracted = compared.map(ver => ({
    version: ver,
    metrics: extractModelMetrics(ver.metrics),
  }))

  const rows = METRIC_SPECS.flatMap(spec => {
    const hasAny = extracted.some(item => item.metrics[spec.key] != null)
    if (!hasAny) return []
    const row: Record<string, string | number | null> = { metric: spec.label }
    extracted.forEach((item, idx) => {
      row['v_' + idx] = item.metrics[spec.key]
    })
    return [row]
  })

  if (!compared.length || !rows.length) {
    return <State title="Chưa có chỉ số kiểm định để đối chiếu trong họ mô hình này." />
  }

  const config: ChartConfig = {}
  compared.forEach((ver, idx) => {
    config['v_' + idx] = {
      label: ver.version,
      color: SERIES_COLORS[idx % SERIES_COLORS.length],
    }
  })

  return <>
    {versions.length > 4 && <p className="field-hint">
      Đang đối chiếu <span className="mono">{count(compared.length)}/{count(versions.length)}</span> phiên bản gần nhất.
    </p>}
    <ul className="series-legend">
      {compared.map((ver, idx) => <li key={ver.id}>
        <i aria-hidden="true" style={{ backgroundColor: SERIES_COLORS[idx % SERIES_COLORS.length] }} />
        <span className="mono">{ver.version}</span>
      </li>)}
    </ul>
    <ChartContainer {...pointer.containerProps} config={config} className="ops-metrics-plot">
      <BarChart
        data={rows}
        margin={{ top: 12, right: 16, bottom: 4, left: 2 }}
        accessibilityLayer
        aria-label={`Biểu đồ so sánh chỉ số kiểm định các phiên bản mô hình ${familyLabel}`}
      >
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="metric" tick={axisTick} tickLine={false} axisLine={false} tickMargin={8} minTickGap={10} />
        <YAxis
          domain={[0, 1]}
          tick={axisTick}
          tickLine={false}
          axisLine={false}
          tickMargin={8}
          width={44}
          tickFormatter={value => formatNumber(Number(value))}
        />
        <Tooltip
          trigger={pointer.trigger}
          cursor={{ fill: 'var(--chart-hover)' }}
          content={({ active, payload, label }) => {
            if (!active || !payload?.length) return null
            return <div className="chart-tooltip" role="status" aria-atomic="true">
              <strong>{label}</strong>
              {payload.map((entry, idx) => <span key={String(entry.dataKey ?? idx)}>
                <span className="tooltip-metric">
                  <i className="legend-dot" style={{ backgroundColor: entry.color }} aria-hidden="true" />
                  <span className="mono">{entry.name}</span>
                </span>
                <b>{typeof entry.value === 'number' ? formatNumber(entry.value) : '—'}</b>
              </span>)}
            </div>
          }}
        />
        {compared.map((ver, idx) => <Bar
          key={ver.id}
          dataKey={'v_' + idx}
          name={ver.version}
          fill={SERIES_COLORS[idx % SERIES_COLORS.length]}
          maxBarSize={24}
          radius={[4, 4, 0, 0]}
          isAnimationActive={false}
        />)}
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng chỉ số kiểm định chi tiết">
      <DataTable
        items={extracted}
        rowKey={item => item.version.id}
        caption={`Bảng đối chiếu chỉ số kiểm định (${familyLabel})`}
        columns={[
          { key: 'version', label: 'Phiên bản', cell: item => <strong className="mono">{item.version.version}</strong> },
          { key: 'ap', label: 'AP', className: 'numeric', cell: item => formatNumber(item.metrics.ap) },
          { key: 'roc', label: 'ROC-AUC', className: 'numeric', cell: item => formatNumber(item.metrics.rocAuc) },
          { key: 'precision', label: 'Precision', className: 'numeric', cell: item => formatNumber(item.metrics.precision) },
          { key: 'recall', label: 'Recall', className: 'numeric', cell: item => formatNumber(item.metrics.recall) },
          { key: 'f2', label: 'F2', className: 'numeric', cell: item => formatNumber(item.metrics.f2) },
        ]}
      />
    </ChartDisclosure>
  </>
}
