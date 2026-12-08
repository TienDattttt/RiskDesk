import { useId } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceArea,
  ReferenceLine, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from 'recharts'
import { ChartDisclosure, DataTable, State } from '@/components/common'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import { useIsMobile } from '@/hooks/use-mobile'
import type { Schema } from '@/lib/api'
import { billions as formatBillions, count, number, percent, score } from '@/lib/format'
import { exposureRate } from '@/lib/risk'

type Year = Schema<'AnalyticsYear'>
type Point = Schema<'AnalyticsCompanyPoint'>
type Bin = Schema<'HistogramBin'>
type FiscalRow = Schema<'CompanyFinancialYear'>
type Amount = Exclude<keyof Schema<'ReportedFinancials'>, 'entity_type' | 'exchange'>
type TooltipRow = { label: string; value: string; color?: string }

const axis = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }
const cursor = { stroke: 'var(--chart-guide)', strokeDasharray: '4 4', strokeWidth: 1 }
const hoverDot = { r: 5, stroke: 'var(--surface)', strokeWidth: 2 }
const margin = { top: 14, right: 15, bottom: 5, left: 1 }
const colors = { ml: 'var(--chart-line)', z: 'var(--chart-blue)', alt: 'var(--chart-amber)' }
const axisProps = { tick: axis, tickLine: false, axisLine: false, tickMargin: 8 }
const series: Record<string, { label: string; color: string }> = {
  revenue: { label: 'Doanh thu thuần', color: 'var(--chart-line)' },
  net_income: { label: 'Lợi nhuận sau thuế', color: 'var(--chart-blue)' },
  ebit: { label: 'Lợi nhuận trước lãi vay và thuế', color: 'var(--chart-amber)' },
  total_assets: { label: 'Tổng tài sản', color: 'var(--chart-line)' },
  liabilities: { label: 'Nợ phải trả', color: 'var(--chart-blue)' },
  equity: { label: 'Vốn chủ sở hữu', color: 'var(--chart-amber)' },
  cfo: { label: 'Kinh doanh', color: 'var(--chart-line)' },
  cfi: { label: 'Đầu tư', color: 'var(--chart-blue)' },
  cff: { label: 'Tài chính', color: 'var(--chart-amber)' },
}

export const componentLabels: Record<Schema<'AltmanComponent'>['key'], string> = {
  working_capital: 'Vốn lưu động / tài sản',
  retained_earnings: 'Lợi nhuận giữ lại / tài sản',
  ebit: 'EBIT / tài sản',
  book_equity: 'Vốn chủ sở hữu / nợ',
}

const compact = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 })
const axisNumber = (value: number) => {
  if (!Number.isFinite(value)) return '—'
  const rounded = Math.round(value * 100) / 100
  if (rounded === 0) return compact.format(0)
  return (rounded < 0 ? '−' : '') + compact.format(Math.abs(rounded))
}
export const billion = (value: number | null | undefined) => (
  value == null || !Number.isFinite(value) ? '—' : formatBillions(value) + ' tỷ đồng'
)
const pctTick = (value: number) => number(value) + '%'
const formatBinBound = (value: number) => value.toFixed(1).replace('.', ',')

function PlotTooltip({ title, rows }: { title: string; rows: TooltipRow[] }) {
  return <div className="chart-tooltip analytics-tooltip" role="status" aria-atomic="true">
    <strong>{title}</strong>
    {rows.map(item => <span key={item.label}>
      <span>{item.color && <i aria-hidden style={{ backgroundColor: item.color }} />}{item.label}</span><b>{item.value}</b>
    </span>)}
  </div>
}

function SeriesLegend({ entries }: { entries: { label: string; color: string }[] }) {
  return <ul className="series-legend">{entries.map(item => <li key={item.label}>
    <i aria-hidden style={{ backgroundColor: item.color }} />{item.label}
  </li>)}</ul>
}

export function MarketTrend({ rows, selected, showReference = false }: { rows: Year[]; selected: number; showReference?: boolean }) {
  const pointer = useChartPointer()
  const config = {
    ml: { label: 'Dự báo rủi ro cao', color: colors.ml },
    z: { label: 'Altman Z″ · vùng kiệt quệ', color: colors.z },
  } satisfies ChartConfig
  const data = rows.map(row => ({
    ...row, ml: exposureRate(row.high, row.scored), z: exposureRate(row.altman_distress, row.altman_scored),
  }))
  return <>
    {showReference && <SeriesLegend entries={[config.ml, config.z]} />}
    <ChartContainer {...pointer.containerProps} config={config} className="analytics-plot">
      <LineChart data={data} margin={margin} accessibilityLayer aria-label="Tỷ lệ dự báo rủi ro cao qua các năm">
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" {...axisProps} minTickGap={14} />
        <YAxis {...axisProps} width={46} tickFormatter={pctTick} domain={[0, 'auto']} />
        <ReferenceLine x={selected} stroke="var(--chart-guide)" strokeDasharray="4 4" />
        <Tooltip trigger={pointer.trigger} filterNull={false} cursor={cursor} content={({ active, payload }) => {
          const row = payload?.[0]?.payload as typeof data[number] | undefined
          if (!active || !row) return null
          return <PlotTooltip title={'Năm ' + row.year} rows={[
            { label: 'Dự báo rủi ro cao', value: row.scored ? percent(row.ml) + ' (' + count(row.high) + '/' + count(row.scored) + ')' : '—', color: colors.ml },
            ...(showReference ? [{ label: 'Altman · Vùng kiệt quệ', value: row.altman_scored ? percent(row.z) + ' (' + count(row.altman_distress) + '/' + count(row.altman_scored) + ')' : '—', color: colors.z }] : []),
          ]} />
        }} />
        <Line type="linear" dataKey="ml" stroke={colors.ml} strokeWidth={2.6} dot={false} activeDot={{ ...hoverDot, fill: colors.ml }} isAnimationActive={false} />
        {showReference && <Line type="linear" dataKey="z" stroke={colors.z} strokeWidth={2.3} dot={false} activeDot={{ ...hoverDot, fill: colors.z }} isAnimationActive={false} />}
      </LineChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng xu hướng thị trường theo năm">
      <DataTable
        items={[...data].reverse()}
        rowKey={row => row.year}
        caption="Tỷ lệ doanh nghiệp rủi ro cao và Altman Z″ qua các năm"
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: row => row.year },
          { key: 'ml', label: 'Rủi ro cao (ML)', className: 'numeric', cell: row => row.scored ? `${percent(row.ml)} (${count(row.high)}/${count(row.scored)})` : '—' },
          ...(showReference ? [{
            key: 'z',
            label: 'Altman kiệt quệ',
            className: 'numeric',
            cell: (row: typeof data[number]) => row.altman_scored ? `${percent(row.z)} (${count(row.altman_distress)}/${count(row.altman_scored)})` : '—',
          }] : []),
        ]}
      />
    </ChartDisclosure>
  </>
}

export function binLabel(bin: Bin) {
  return formatBinBound(bin.lower) + '–' + formatBinBound(bin.upper)
}

export function RiskHistogram({
  bins,
  selected,
  onSelect,
  threshold,
}: {
  bins: Bin[]
  selected: number | null
  onSelect: (index: number) => void
  threshold?: number | null
}) {
  const pointer = useChartPointer()
  const safeThreshold = threshold != null && Number.isFinite(threshold) ? threshold : null
  const half = safeThreshold != null ? safeThreshold / 2 : null
  const totalCount = bins.reduce((sum, bin) => sum + bin.count, 0)
  const data = bins.map(bin => {
    let toneColor = colors.ml
    let tierLabel: string | null = null
    if (safeThreshold != null && half != null) {
      if (bin.lower >= safeThreshold) {
        toneColor = 'var(--risk-high)'
        tierLabel = 'Vùng Cao (≥ ngưỡng)'
      } else if (bin.upper > half) {
        toneColor = 'var(--risk-medium)'
        tierLabel = 'Vùng Trung bình'
      } else {
        toneColor = 'var(--risk-low)'
        tierLabel = 'Vùng Thấp'
      }
    }
    return {
      ...bin,
      range: binLabel(bin),
      toneColor,
      tierLabel,
      share: exposureRate(bin.count, totalCount),
    }
  })

  const halfBin = half != null
    ? (data.find(item => half >= item.lower && half < item.upper) ?? data.at(-1))
    : undefined
  const thresholdBin = safeThreshold != null
    ? (data.find(item => safeThreshold >= item.lower && safeThreshold < item.upper) ?? data.at(-1))
    : undefined

  return <>
    {safeThreshold != null && <SeriesLegend entries={[
      { label: 'Thấp', color: 'var(--risk-low)' },
      { label: 'Trung bình', color: 'var(--risk-medium)' },
      { label: 'Cao (≥ ngưỡng)', color: 'var(--risk-high)' },
    ]} />}
    <ChartContainer {...pointer.containerProps} config={{ count: { label: 'Doanh nghiệp', color: colors.ml } }} className="analytics-plot">
      <BarChart data={data} margin={margin} accessibilityLayer aria-label="Phân bố điểm dự báo theo khoảng 0,1 điểm">
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="range" {...axisProps} interval="preserveStartEnd" minTickGap={14} />
        <YAxis {...axisProps} width={40} allowDecimals={false} />
        {halfBin && <ReferenceLine x={halfBin.range} stroke="var(--risk-medium)" strokeDasharray="4 4" />}
        {thresholdBin && <ReferenceLine x={thresholdBin.range} stroke="var(--risk-high)" strokeDasharray="4 4" />}
        <Tooltip trigger={pointer.trigger} cursor={{ fill: 'var(--chart-hover)' }} content={({ active, payload }) => {
          const bin = payload?.[0]?.payload as typeof data[number] | undefined
          if (!active || !bin) return null
          return <PlotTooltip title={'Điểm dự báo ' + bin.range} rows={[
            { label: 'Doanh nghiệp', value: count(bin.count) + (bin.share != null ? ` (${percent(bin.share)})` : ''), color: bin.toneColor },
            ...(bin.tierLabel ? [{ label: 'Phân vùng', value: bin.tierLabel }] : []),
          ]} />
        }} />
        <Bar dataKey="count" radius={[4, 4, 0, 0]} maxBarSize={38} fill={colors.ml} isAnimationActive={false} onClick={(_, index) => onSelect(index)} cursor="pointer">
          {data.map((bin, index) => <Cell
            key={bin.lower}
            fill={bin.toneColor}
            fillOpacity={selected === null || selected === index ? 0.86 : 0.35}
          />)}
        </Bar>
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng phân bố điểm dự báo">
      <DataTable
        items={data}
        rowKey={item => item.lower}
        caption="Bảng phân bố điểm dự báo theo khoảng 0,1 điểm"
        columns={[
          { key: 'range', label: 'Khoảng điểm', className: 'numeric', cell: item => item.range },
          { key: 'count', label: 'Doanh nghiệp', className: 'numeric', cell: item => count(item.count) },
          { key: 'share', label: 'Tỷ trọng', className: 'numeric', cell: item => percent(item.share) },
        ]}
      />
    </ChartDisclosure>
  </>
}

export function ScoreScatter({ companies, low, high, onOpen }: {
  companies: Point[]; low: number; high: number; onOpen: (ticker: string) => void
}) {
  const pointer = useChartPointer()
  const points = companies.flatMap(company => company.ml_score == null || company.altman_z == null ? [] : [{
    ...company, x: Math.asinh(company.altman_z), y: company.ml_score,
  }])
  const positions = points.map(point => point.x)
  const minimum = Math.min(0, ...positions)
  const maximum = Math.max(Math.asinh(high), ...positions)
  const ticks = [...new Set([-100, -10, -2, 0, low, high, 10, 100, 1000])]
    .map(value => Math.asinh(value)).filter(value => value >= minimum && value <= maximum)
  const exchangeColors: Record<string, string> = { HOSE: colors.ml, HNX: colors.z }
  const exchanges = [...new Set(points.map(item => item.exchange))].sort()
  return <>
    <SeriesLegend entries={exchanges.map(name => ({ label: name, color: exchangeColors[name] ?? colors.alt }))} />
    <ChartContainer {...pointer.containerProps} config={{}} className="analytics-plot">
      <ScatterChart margin={margin} accessibilityLayer aria-label="So sánh Altman Z″ và điểm dự báo cho từng doanh nghiệp">
        <CartesianGrid stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis type="number" dataKey="x" name="Altman Z″" {...axisProps} domain={[minimum, maximum]} ticks={ticks}
          tickFormatter={value => number(Math.round(Math.sinh(value) * 100) / 100)} />
        <YAxis type="number" dataKey="y" name="Điểm dự báo" {...axisProps} width={52} tickFormatter={score} domain={[0, 1]} />
        <ReferenceLine x={Math.asinh(low)} stroke="var(--risk-high)" strokeDasharray="4 4" />
        <ReferenceLine x={Math.asinh(high)} stroke="var(--risk-low)" strokeDasharray="4 4" />
        <Tooltip trigger={pointer.trigger} cursor={cursor} content={({ active, payload }) => {
          const point = payload?.[0]?.payload as typeof points[number] | undefined
          if (!active || !point) return null
          return <PlotTooltip title={point.ticker + ' · ' + point.exchange} rows={[
            { label: 'Điểm dự báo', value: score(point.ml_score) },
            { label: 'Altman Z″', value: number(point.altman_z) },
          ]} />
        }} />
        {exchanges.map(name => <Scatter key={name} name={name} data={points.filter(item => item.exchange === name)}
          fill={exchangeColors[name] ?? colors.alt} fillOpacity={0.62} stroke="var(--surface)" strokeWidth={0.5}
          isAnimationActive={false} cursor="pointer" onClick={point => {
            const company = point.payload as typeof points[number] | undefined
            if (company?.ticker) onOpen(company.ticker)
          }} />)}
      </ScatterChart>
    </ChartContainer>
    <p className="field-hint">
      Trục ngang (Altman Z″) dùng thang asinh, một phép biến đổi giúp thu gọn các giá trị cực lớn và giữ rõ vùng tham chiếu {number(low)}–{number(high)} khi có giá trị âm sâu hoặc rất lớn.
    </p>
    <ChartDisclosure summary="Xem bảng đối chiếu Altman Z″ và điểm dự báo">
      <DataTable
        items={[...points].sort((a, b) => (b.ml_score ?? -1) - (a.ml_score ?? -1))}
        rowKey={item => item.ticker}
        caption="Danh sách doanh nghiệp đối chiếu điểm dự báo và Altman Z″"
        columns={[
          { key: 'ticker', label: 'Mã', cell: item => <button type="button" className="text-link mono" onClick={() => onOpen(item.ticker)}>{item.ticker}</button> },
          { key: 'name', label: 'Doanh nghiệp', cell: item => <span className="wrap-cell">{item.name}</span> },
          { key: 'exchange', label: 'Sàn', cell: item => <span className="exchange">{item.exchange}</span> },
          { key: 'ml_score', label: 'Điểm ML', className: 'numeric', cell: item => score(item.ml_score) },
          { key: 'altman_z', label: 'Altman Z″', className: 'numeric', cell: item => number(item.altman_z) },
        ]}
      />
    </ChartDisclosure>
  </>
}

export function CompanyZTrend({ rows, low, high, selected }: { rows: FiscalRow[]; low: number; high: number; selected: number }) {
  const id = useId().replace(/[^\w-]/g, '')
  const pointer = useChartPointer()
  const rawScores = rows.flatMap(row => row.altman.value != null && Number.isFinite(row.altman.value) ? [row.altman.value] : [])
  const rawFloor = Math.min(0, low, ...rawScores)
  const rawCeiling = Math.max(high, ...rawScores)
  const clampMin = Math.min(-6, low - 4)
  const clampMax = Math.max(12, high * 4)
  const bandRatio = rawCeiling > rawFloor ? (high - low) / (rawCeiling - rawFloor) : 1
  const shouldClamp = bandRatio < 0.08
  const floor = shouldClamp ? Math.max(rawFloor, clampMin) : rawFloor
  const ceiling = shouldClamp ? Math.min(rawCeiling, clampMax) : rawCeiling
  const hasOutliers = shouldClamp && rawScores.some(value => value < floor || value > ceiling)

  const data = rows.map(row => {
    const raw = row.altman.value != null && Number.isFinite(row.altman.value) ? row.altman.value : null
    const plotValue = raw == null ? null : shouldClamp ? Math.max(floor, Math.min(ceiling, raw)) : raw
    return {
      year: row.year,
      value: raw,
      plotValue,
      ml: row.ml_score,
      clamped: raw != null && plotValue !== raw,
    }
  })

  return <>
    <SeriesLegend entries={[
      { label: 'Altman Z″', color: colors.ml },
      { label: `Vùng kiệt quệ (< ${axisNumber(low)})`, color: 'var(--risk-high)' },
      { label: `Vùng xám (${axisNumber(low)}–${axisNumber(high)})`, color: 'var(--risk-medium)' },
      { label: `Vùng an toàn (> ${axisNumber(high)})`, color: 'var(--risk-low)' },
    ]} />
    <ChartContainer {...pointer.containerProps} config={{ plotValue: { label: 'Altman Z″', color: colors.ml } }} className="analytics-plot">
      <LineChart data={data} margin={margin} accessibilityLayer aria-label="Diễn biến Altman Z″ theo năm" id={id}>
        <ReferenceArea y1={floor} y2={low} fill="var(--risk-high)" fillOpacity={0.09} />
        <ReferenceArea y1={low} y2={high} fill="var(--risk-medium)" fillOpacity={0.08} />
        <ReferenceArea y1={high} y2={ceiling} fill="var(--risk-low)" fillOpacity={0.08} />
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" {...axisProps} minTickGap={14} />
        <YAxis {...axisProps} width={54} tickFormatter={axisNumber} domain={[floor, ceiling]} />
        {floor < 0 && ceiling > 0 && <ReferenceLine y={0} stroke="var(--chart-guide)" />}
        <ReferenceLine y={low} stroke="var(--risk-high)" strokeDasharray="4 4" />
        <ReferenceLine y={high} stroke="var(--risk-low)" strokeDasharray="4 4" />
        <ReferenceLine x={selected} stroke="var(--chart-guide)" strokeDasharray="4 4" />
        <Tooltip trigger={pointer.trigger} filterNull={false} cursor={cursor} content={({ active, payload }) => {
          const item = payload?.[0]?.payload as typeof data[number] | undefined
          return active && item ? <PlotTooltip title={'Năm ' + item.year} rows={[
            { label: 'Altman Z″', value: number(item.value), color: colors.ml },
            { label: 'Điểm dự báo', value: score(item.ml) },
          ]} /> : null
        }} />
        <Line type="linear" dataKey="plotValue" stroke={colors.ml} strokeWidth={2.6} dot={{ r: 3, fill: colors.ml }}
          activeDot={{ ...hoverDot, fill: colors.ml }} isAnimationActive={false} />
      </LineChart>
    </ChartContainer>
    {hasOutliers && <p className="field-hint">
      Một số năm có Altman Z″ ngoại lai (ngoài khoảng {axisNumber(floor)} đến {axisNumber(ceiling)}); trục dọc được giới hạn để giữ rõ vùng tham chiếu {axisNumber(low)}–{axisNumber(high)} — xem giá trị gốc khi chọn điểm trên biểu đồ hoặc trong bảng số liệu.
    </p>}
    <ChartDisclosure summary="Xem bảng diễn biến Altman Z″ theo năm">
      <DataTable
        items={[...data].reverse()}
        rowKey={item => item.year}
        caption="Diễn biến Altman Z″ và điểm dự báo theo năm"
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: item => item.year },
          { key: 'altman', label: 'Altman Z″', className: 'numeric', cell: item => number(item.value) },
          { key: 'ml', label: 'Điểm dự báo ML', className: 'numeric', cell: item => score(item.ml) },
        ]}
      />
    </ChartDisclosure>
  </>
}

export const statements = {
  earnings: ['revenue', 'net_income', 'ebit'],
  balance: ['total_assets', 'liabilities', 'equity'],
  cash: ['cfo', 'cfi', 'cff'],
} as const satisfies Record<string, readonly Amount[]>

export function FinancialBars({ rows, kind, selected }: { rows: FiscalRow[]; kind: keyof typeof statements; selected: number }) {
  const pointer = useChartPointer()
  const keys = statements[kind]
  const data = rows.map(row => ({
    year: row.year,
    ...Object.fromEntries(keys.map(key => [key, row.financials?.[key] == null ? null : row.financials[key] / 1e9])),
    report: row.financials,
  }))
  return <>
    <SeriesLegend entries={keys.map(key => series[key])} />
    <ChartContainer {...pointer.containerProps} config={Object.fromEntries(keys.map(key => [key, series[key]]))} className="analytics-plot">
      <BarChart data={data} margin={margin} stackOffset="sign" accessibilityLayer aria-label="Số liệu báo cáo tài chính theo năm, tỷ đồng">
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" {...axisProps} minTickGap={14} />
        <YAxis {...axisProps} width={70} tickFormatter={axisNumber} />
        <ReferenceLine y={0} stroke="var(--chart-guide)" />
        <ReferenceLine x={selected} stroke="var(--chart-guide)" strokeDasharray="4 4" />
        <Tooltip trigger={pointer.trigger} filterNull={false} cursor={{ fill: 'var(--chart-hover)' }} content={({ active, payload }) => {
          const row = payload?.[0]?.payload as typeof data[number] | undefined
          return active && row ? <PlotTooltip title={'Năm ' + row.year} rows={keys.map(key => ({
            label: series[key].label, color: series[key].color, value: billion(row.report?.[key]),
          }))} /> : null
        }} />
        {keys.map(key => <Bar key={key} dataKey={key} fill={series[key].color} stackId={kind === 'cash' ? 'cash' : undefined}
          maxBarSize={35} isAnimationActive={false} />)}
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng báo cáo tài chính (tỷ đồng)">
      <DataTable
        items={[...data].reverse()}
        rowKey={row => row.year}
        caption="Số liệu báo cáo tài chính theo năm (tỷ đồng)"
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: row => row.year },
          ...keys.map(key => ({
            key,
            label: series[key].label,
            className: 'numeric',
            cell: (row: typeof data[number]) => billion(row.report?.[key]),
          })),
        ]}
      />
    </ChartDisclosure>
  </>
}

export function ContributionWaterfall({ value, items }: { value: number; items: Schema<'AltmanComponent'>[] }) {
  const pointer = useChartPointer()
  const isMobile = useIsMobile()
  if (!items.length) {
    return <State title="Chưa có thành phần đóng góp vào Altman Z″." />
  }

  let total = 0
  const shortNames = {
    working_capital: 'Vốn lưu động',
    retained_earnings: 'LN giữ lại',
    ebit: 'EBIT',
    book_equity: 'Vốn sổ sách',
  }
  const mobileNames = {
    working_capital: 'VLĐ',
    retained_earnings: 'LN giữ lại',
    ebit: 'EBIT',
    book_equity: 'Vốn CSH',
  }
  const data = items.map(item => {
    const start = total
    total += item.contribution
    return {
      key: item.key,
      label: isMobile ? mobileNames[item.key] : shortNames[item.key],
      fullLabel: componentLabels[item.key],
      span: [Math.min(start, total), Math.max(start, total)],
      value: item.contribution,
      total,
      final: false,
    }
  })
  data.push({
    key: 'ebit',
    label: isMobile ? 'Z″' : 'Altman Z″',
    fullLabel: 'Altman Z″',
    span: [Math.min(0, value), Math.max(0, value)],
    value,
    total: value,
    final: true,
  })

  return <>
    <SeriesLegend entries={[
      { label: 'Tăng Z″ (giảm rủi ro)', color: colors.ml },
      { label: 'Giảm Z″ (tăng rủi ro)', color: 'var(--risk-high)' },
      { label: 'Tổng điểm Altman Z″', color: colors.z },
    ]} />
    <ChartContainer {...pointer.containerProps} config={{}} className="analytics-plot contribution-plot">
      <BarChart data={data} margin={margin} accessibilityLayer aria-label="Đóng góp lũy kế của từng tỷ số vào Altman Z″">
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="label" {...axisProps} interval={0} minTickGap={4} />
        <YAxis {...axisProps} width={52} tickFormatter={axisNumber} />
        <ReferenceLine y={0} stroke="var(--chart-guide)" />
        <Tooltip trigger={pointer.trigger} cursor={{ fill: 'var(--chart-hover)' }} content={({ active, payload }) => {
          const item = payload?.[0]?.payload as typeof data[number] | undefined
          return active && item ? <PlotTooltip title={item.fullLabel} rows={[
            { label: item.final ? 'Điểm' : 'Đóng góp', value: number(item.value) },
            ...(!item.final ? [{ label: 'Lũy kế', value: number(item.total) }] : []),
          ]} /> : null
        }} />
        <Bar dataKey="span" maxBarSize={38} isAnimationActive={false}>
          {data.map(item => <Cell key={item.fullLabel} fill={item.final ? colors.z : item.value >= 0 ? colors.ml : 'var(--risk-high)'} />)}
        </Bar>
      </BarChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng đóng góp từng thành phần Altman Z″">
      <DataTable
        items={data}
        rowKey={item => item.fullLabel}
        caption="Đóng góp lũy kế của từng tỷ số vào Altman Z″"
        columns={[
          { key: 'component', label: 'Thành phần', cell: item => item.fullLabel },
          { key: 'value', label: 'Đóng góp / Điểm', className: 'numeric', cell: item => number(item.value) },
          { key: 'total', label: 'Lũy kế', className: 'numeric', cell: item => number(item.total) },
        ]}
      />
    </ChartDisclosure>
  </>
}
