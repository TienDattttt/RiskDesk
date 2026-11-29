import { useId } from 'react'
import {
  Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ReferenceArea,
  ReferenceLine, Scatter, ScatterChart, Tooltip, XAxis, YAxis,
} from 'recharts'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import type { Schema } from '@/lib/api'
import { count, number, percent, score } from '@/lib/format'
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
  ebit: { label: 'LN trước lãi vay và thuế', color: 'var(--chart-amber)' },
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
const axisNumber = (value: number) => compact.format(value)
export const billion = (value: number | null | undefined) => value == null ? 'Thiếu dữ liệu' : axisNumber(value / 1e9) + ' tỷ đồng'
const pctTick = (value: number) => number(value) + '%'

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
        <XAxis dataKey="year" {...axisProps} />
        <YAxis {...axisProps} width={44} tickFormatter={pctTick} domain={[0, 'auto']} />
        <ReferenceLine x={selected} stroke="var(--chart-guide)" strokeDasharray="4 4" />
        <Tooltip trigger={pointer.trigger} filterNull={false} cursor={cursor} content={({ active, payload }) => {
          const row = payload?.[0]?.payload as typeof data[number] | undefined
          if (!active || !row) return null
          return <PlotTooltip title={'Năm ' + row.year} rows={[
            { label: 'Dự báo rủi ro cao', value: row.scored ? percent(row.ml) + ' (' + count(row.high) + '/' + count(row.scored) + ')' : 'Thiếu dữ liệu', color: colors.ml },
            ...(showReference ? [{ label: 'Altman · Vùng kiệt quệ', value: row.altman_scored ? percent(row.z) + ' (' + count(row.altman_distress) + '/' + count(row.altman_scored) + ')' : 'Thiếu dữ liệu', color: colors.z }] : []),
          ]} />
        }} />
        <Line type="linear" dataKey="ml" stroke={colors.ml} strokeWidth={2.6} dot={false} activeDot={{ ...hoverDot, fill: colors.ml }} isAnimationActive={false} />
        {showReference && <Line type="linear" dataKey="z" stroke={colors.z} strokeWidth={2.3} dot={false} activeDot={{ ...hoverDot, fill: colors.z }} isAnimationActive={false} />}
      </LineChart>
    </ChartContainer>
  </>
}

export function binLabel(bin: Bin) {
  return Math.round(bin.lower * 100) + '–' + Math.round(bin.upper * 100) + '%'
}

export function RiskHistogram({ bins, selected, onSelect }: { bins: Bin[]; selected: number | null; onSelect: (index: number) => void }) {
  const data = bins.map(bin => ({ ...bin, range: binLabel(bin) }))
  return <ChartContainer config={{ count: { label: 'Doanh nghiệp', color: colors.ml } }} className="analytics-plot">
    <BarChart data={data} margin={margin} accessibilityLayer aria-label="Phân bố điểm dự báo theo khoảng 10 điểm phần trăm">
      <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
      <XAxis dataKey="range" {...axisProps} interval="preserveStartEnd" minTickGap={14} />
      <YAxis {...axisProps} width={38} allowDecimals={false} />
      <Tooltip cursor={{ fill: 'var(--chart-hover)' }} content={({ active, payload }) => {
        const bin = payload?.[0]?.payload as typeof data[number] | undefined
        return active && bin ? <PlotTooltip title={'Điểm dự báo ' + bin.range} rows={[{ label: 'Doanh nghiệp', value: count(bin.count) }]} /> : null
      }} />
      <Bar dataKey="count" radius={[4, 4, 0, 0]} maxBarSize={38} fill={colors.ml} isAnimationActive={false} onClick={(_, index) => onSelect(index)} cursor="pointer">
        {data.map((bin, index) => <Cell key={bin.lower} fillOpacity={selected === null || selected === index ? 0.86 : 0.35} />)}
      </Bar>
    </BarChart>
  </ChartContainer>
}

export function ScoreScatter({ companies, low, high, onOpen }: {
  companies: Point[]; low: number; high: number; onOpen: (ticker: string) => void
}) {
  const points = companies.flatMap(company => company.ml_score == null || company.altman_z == null ? [] : [{
    ...company, x: Math.asinh(company.altman_z), y: company.ml_score * 100,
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
    <ChartContainer config={{}} className="analytics-plot" style={{ touchAction: 'pan-y' }}>
      <ScatterChart margin={margin} accessibilityLayer aria-label="So sánh Altman Z″ và điểm dự báo cho từng doanh nghiệp">
        <CartesianGrid stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis type="number" dataKey="x" name="Altman Z″" {...axisProps} domain={[minimum, maximum]} ticks={ticks}
          tickFormatter={value => number(Math.round(Math.sinh(value) * 100) / 100)} />
        <YAxis type="number" dataKey="y" name="Điểm dự báo" {...axisProps} width={44} tickFormatter={pctTick} domain={[0, 100]} />
        <ReferenceLine x={Math.asinh(low)} stroke="var(--risk-high)" strokeDasharray="4 4" />
        <ReferenceLine x={Math.asinh(high)} stroke="var(--risk-low)" strokeDasharray="4 4" />
        <Tooltip cursor={cursor} content={({ active, payload }) => {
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
  </>
}

export function CompanyZTrend({ rows, low, high, selected }: { rows: FiscalRow[]; low: number; high: number; selected: number }) {
  const id = useId().replace(/[^\w-]/g, '')
  const pointer = useChartPointer()
  const data = rows.map(row => ({ year: row.year, value: row.altman.value, ml: row.ml_score }))
  const scores = data.flatMap(row => row.value == null ? [] : [row.value])
  const floor = Math.min(0, low, ...scores)
  const ceiling = Math.max(high, ...scores)
  return <ChartContainer {...pointer.containerProps} config={{ value: { label: 'Altman Z″', color: colors.ml } }} className="analytics-plot">
    <LineChart data={data} margin={margin} accessibilityLayer aria-label="Diễn biến Altman Z″ theo năm" id={id}>
      <ReferenceArea y1={floor} y2={low} fill="var(--risk-high)" fillOpacity={0.09} />
      <ReferenceArea y1={low} y2={high} fill="var(--risk-medium)" fillOpacity={0.08} />
      <ReferenceArea y1={high} y2={ceiling} fill="var(--risk-low)" fillOpacity={0.08} />
      <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
      <XAxis dataKey="year" {...axisProps} />
      <YAxis {...axisProps} width={50} tickFormatter={axisNumber} domain={[floor, ceiling]} />
      <ReferenceLine y={low} stroke="var(--risk-high)" strokeDasharray="4 4" />
      <ReferenceLine y={high} stroke="var(--risk-low)" strokeDasharray="4 4" />
      <ReferenceLine x={selected} stroke="var(--chart-guide)" strokeDasharray="4 4" />
      <Tooltip trigger={pointer.trigger} filterNull={false} cursor={cursor} content={({ active, payload }) => {
        const item = payload?.[0]?.payload as typeof data[number] | undefined
        return active && item ? <PlotTooltip title={'Năm ' + item.year} rows={[
          { label: 'Altman Z″', value: number(item.value), color: colors.ml }, { label: 'Điểm dự báo', value: score(item.ml) },
        ]} /> : null
      }} />
      <Line type="linear" dataKey="value" stroke={colors.ml} strokeWidth={2.6} dot={{ r: 3, fill: colors.ml }}
        activeDot={{ ...hoverDot, fill: colors.ml }} isAnimationActive={false} />
    </LineChart>
  </ChartContainer>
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
        <XAxis dataKey="year" {...axisProps} />
        <YAxis {...axisProps} width={62} tickFormatter={axisNumber} />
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
  </>
}

export function ContributionWaterfall({ value, items }: { value: number; items: Schema<'AltmanComponent'>[] }) {
  const pointer = useChartPointer()
  let total = 0
  const shortNames = { working_capital: 'Vốn lưu động', retained_earnings: 'LN giữ lại', ebit: 'EBIT', book_equity: 'Vốn sổ sách' }
  const data = items.map(item => {
    const start = total
    total += item.contribution
    return { label: shortNames[item.key], span: [Math.min(start, total), Math.max(start, total)], value: item.contribution, total, final: false }
  })
  data.push({ label: 'Altman Z″', span: [Math.min(0, value), Math.max(0, value)], value, total: value, final: true })
  return <ChartContainer {...pointer.containerProps} config={{}} className="analytics-plot contribution-plot">
    <BarChart data={data} margin={margin} accessibilityLayer aria-label="Đóng góp lũy kế của từng tỷ số vào Altman Z″">
      <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
      <XAxis dataKey="label" {...axisProps} minTickGap={6} />
      <YAxis {...axisProps} width={48} tickFormatter={axisNumber} />
      <ReferenceLine y={0} stroke="var(--chart-guide)" />
      <Tooltip trigger={pointer.trigger} cursor={{ fill: 'var(--chart-hover)' }} content={({ active, payload }) => {
        const item = payload?.[0]?.payload as typeof data[number] | undefined
        return active && item ? <PlotTooltip title={item.label} rows={[
          { label: item.final ? 'Điểm' : 'Đóng góp', value: number(item.value) },
          ...(!item.final ? [{ label: 'Lũy kế', value: number(item.total) }] : []),
        ]} /> : null
      }} />
      <Bar dataKey="span" maxBarSize={38} isAnimationActive={false}>
        {data.map(item => <Cell key={item.label} fill={item.final ? colors.z : item.value >= 0 ? colors.ml : 'var(--risk-high)'} />)}
      </Bar>
    </BarChart>
  </ChartContainer>
}
