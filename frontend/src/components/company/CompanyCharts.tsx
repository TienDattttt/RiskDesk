import { useId } from 'react'
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  Rectangle,
  ReferenceArea,
  ReferenceLine,
  Tooltip,
  XAxis,
  YAxis,
  type BarShapeProps,
} from 'recharts'
import { billion } from '@/components/analytics-charts'
import { ChartDisclosure, DataTable, State } from '@/components/common'
import { ChartContainer, type ChartConfig } from '@/components/ui/chart'
import { useChartPointer } from '@/hooks/use-chart-pointer'
import { useIsMobile } from '@/hooks/use-mobile'
import type { Schema } from '@/lib/api'
import { financialRatio, normalizeInterestExpense } from '@/lib/financial'
import { number, percent, score } from '@/lib/format'
import { riskLabels, type RiskLevel } from '@/lib/risk'

const axisTick = { fontFamily: 'var(--font-mono)', fontSize: 10, fill: 'var(--faint)' }
const axisProps = { tick: axisTick, tickLine: false, axisLine: false, tickMargin: 8 }
const margin = { top: 14, right: 16, bottom: 4, left: 2 }
const guideCursor = { stroke: 'var(--chart-guide)', strokeDasharray: '4 4', strokeWidth: 1 }
const hoverDot = { r: 5, stroke: 'var(--surface)', strokeWidth: 2 }
const COMPANY_COLORS = ['var(--chart-line)', 'var(--chart-blue)', 'var(--chart-amber)', 'var(--risk-high)'] as const
const compact = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 })
const compactAxis = (value: number) => {
  if (!Number.isFinite(value)) return '—'
  const rounded = Math.round(value * 100) / 100
  if (rounded === 0) return compact.format(0)
  return (rounded < 0 ? '−' : '') + compact.format(Math.abs(rounded))
}

function SignedBarShape(props: BarShapeProps) {
  const { x, y, width, height, fill, value } = props
  if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(width) || !Number.isFinite(height) || height === 0 || width === 0) {
    return null
  }
  const rawValue = Array.isArray(value) ? value[1] - value[0] : value
  const isNegative = rawValue < 0 || height < 0
  const topY = height < 0 ? y + height : y
  const absHeight = Math.abs(height)
  const radius: [number, number, number, number] = isNegative ? [0, 0, 4, 4] : [4, 4, 0, 0]
  return <Rectangle x={x} y={topY} width={width} height={absHeight} fill={fill} radius={radius} />
}

function LegendRow({ entries }: { entries: Array<{ label: string; color: string }> }) {
  return <ul className="series-legend">
    {entries.map(item => <li key={item.label}>
      <i aria-hidden="true" style={{ backgroundColor: item.color }} />{item.label}
    </li>)}
  </ul>
}

export type ScoreHistoryChartPoint = {
  year: number
  value: number | null
  threshold: number | null
  riskLevel: RiskLevel | null
  interestShortfall: boolean | null
}

export function CompanyScoreHistoryChart({
  points,
  selectedYear,
  fallbackThreshold,
  label = 'Lịch sử điểm dự báo kiệt quệ tài chính',
}: {
  points: ScoreHistoryChartPoint[]
  selectedYear: number
  fallbackThreshold?: number | null
  label?: string
}) {
  const id = 'score-hist-' + useId().replaceAll(/[^\w-]/g, '')
  const pointer = useChartPointer()
  const activeThreshold = points.find(p => p.threshold != null)?.threshold ?? fallbackThreshold ?? null
  const halfThreshold = activeThreshold != null ? activeThreshold / 2 : null
  const values = points.flatMap(p => p.value == null ? [] : [p.value])
  const maxVal = Math.min(1, Math.max(0.25, ...values, activeThreshold != null ? activeThreshold * 1.15 : 0))
  const hasShortfall = points.some(p => p.interestShortfall === true)

  if (!values.length) return <State title="Chưa có dự báo trong giai đoạn này." />

  return <>
    <LegendRow entries={[
      { label: 'Điểm dự báo', color: 'var(--chart-line)' },
      ...(activeThreshold != null ? [
        { label: `Ngưỡng (${score(activeThreshold)})`, color: 'var(--risk-high)' },
        { label: `Nửa ngưỡng (${score(halfThreshold)})`, color: 'var(--risk-medium)' },
      ] : []),
      ...(hasShortfall ? [{ label: 'EBIT < Chi phí lãi vay', color: 'var(--negative)' }] : []),
    ]} />
    <ChartContainer
      {...pointer.containerProps}
      config={{ value: { label: 'Điểm dự báo', color: 'var(--chart-line)' } }}
      className="company-plot"
    >
      <AreaChart data={points} margin={margin} accessibilityLayer aria-label={label}
        aria-description="Dùng phím mũi tên trái và phải để xem từng năm.">
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--chart-line)" stopOpacity={0.14} />
            <stop offset="100%" stopColor="var(--chart-line)" stopOpacity={0.02} />
          </linearGradient>
        </defs>
        {activeThreshold != null && halfThreshold != null && <>
          <ReferenceArea y1={0} y2={Math.min(halfThreshold, maxVal)} fill="var(--risk-low)" fillOpacity={0.07} />
          {halfThreshold < maxVal && <ReferenceArea y1={halfThreshold} y2={Math.min(activeThreshold, maxVal)} fill="var(--risk-medium)" fillOpacity={0.07} />}
          {activeThreshold < maxVal && <ReferenceArea y1={activeThreshold} y2={maxVal} fill="var(--risk-high)" fillOpacity={0.07} />}
        </>}
        <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
        <XAxis dataKey="year" {...axisProps} minTickGap={14} />
        <YAxis {...axisProps} width={52} domain={[0, maxVal]} tickFormatter={v => score(Number(v))} />
        {halfThreshold != null && <ReferenceLine y={halfThreshold} stroke="var(--risk-medium)" strokeDasharray="4 4" />}
        {activeThreshold != null && <ReferenceLine y={activeThreshold} stroke="var(--risk-high)" strokeDasharray="5 4" />}
        <ReferenceLine x={selectedYear} stroke="var(--chart-guide)" strokeDasharray="4 4" />
        <Tooltip
          trigger={pointer.trigger}
          filterNull={false}
          cursor={guideCursor}
          content={({ active, payload }) => {
            const pt = payload?.[0]?.payload as ScoreHistoryChartPoint | undefined
            if (!active || !pt) return null
            const pointThreshold = pt.threshold ?? activeThreshold
            return <div className="chart-tooltip analytics-tooltip" role="status" aria-atomic="true">
              <strong>Năm {pt.year}</strong>
              <span><span>Điểm dự báo</span><b>{score(pt.value)}</b></span>
              {pt.riskLevel && <span><span>Mức rủi ro</span><b>{riskLabels[pt.riskLevel]}</b></span>}
              {pointThreshold != null && <span><span>Ngưỡng cảnh báo</span><b>{score(pointThreshold)}</b></span>}
              {pt.interestShortfall != null && <span>
                <span>EBIT so với chi phí lãi vay</span>
                <b>{pt.interestShortfall ? 'EBIT < Chi phí lãi vay' : 'EBIT ≥ Chi phí lãi vay'}</b>
              </span>}
            </div>
          }}
        />
        <Area
          type="linear"
          dataKey="value"
          name="Điểm dự báo"
          stroke="var(--chart-line)"
          strokeWidth={2.4}
          fill={`url(#${id})`}
          isAnimationActive={false}
          dot={props => {
            const pt = props.payload as ScoreHistoryChartPoint
            if (pt.value == null || !Number.isFinite(props.cx) || !Number.isFinite(props.cy)) {
              return <g key={props.index} />
            }
            if (pt.interestShortfall) {
              return <circle key={props.index} cx={props.cx} cy={props.cy} r={4.6} fill="var(--risk-high)" stroke="var(--surface)" strokeWidth={2} />
            }
            if (pt.year === selectedYear) {
              return <circle key={props.index} cx={props.cx} cy={props.cy} r={4.2} fill="var(--chart-line)" stroke="var(--surface)" strokeWidth={2} />
            }
            return <circle key={props.index} cx={props.cx} cy={props.cy} r={2.4} fill="var(--chart-line)" />
          }}
          activeDot={{ ...hoverDot, fill: 'var(--chart-line)' }}
        />
      </AreaChart>
    </ChartContainer>
    <ChartDisclosure summary="Xem bảng lịch sử điểm và ngưỡng theo năm">
      <DataTable
        items={[...points].filter(p => p.value != null).reverse()}
        rowKey={item => item.year}
        caption="Bảng lịch sử điểm dự báo, ngưỡng cảnh báo và tình trạng EBIT so với chi phí lãi vay"
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: item => item.year },
          { key: 'value', label: 'Điểm dự báo', className: 'numeric', cell: item => score(item.value) },
          { key: 'threshold', label: 'Ngưỡng', className: 'numeric', cell: item => score(item.threshold ?? activeThreshold) },
          { key: 'risk', label: 'Mức rủi ro', cell: item => item.riskLevel ? riskLabels[item.riskLevel] : '—' },
          { key: 'shortfall', label: 'EBIT < Chi phí lãi vay', cell: item => item.interestShortfall == null ? '—' : item.interestShortfall ? 'Có (thiếu hụt)' : 'Không' },
        ]}
      />
    </ChartDisclosure>
  </>
}

export function EbitInterestAndMarginCharts({
  rows,
  selectedYear,
}: {
  rows: Schema<'CompanyFinancialYear'>[]
  selectedYear: number
}) {
  const ebitPointer = useChartPointer()
  const marginPointer = useChartPointer()

  const data = rows.map(row => {
    const f = row.financials
    const normalizedInterest = normalizeInterestExpense(f?.interest_expense)
    const ebitBillions = f?.ebit != null && Number.isFinite(f.ebit) ? f.ebit / 1e9 : null
    const interestBillions = normalizedInterest != null ? normalizedInterest / 1e9 : null
    const grossMargin = financialRatio(f?.gross_profit, f?.revenue)
    const netMargin = financialRatio(f?.net_income, f?.revenue)
    return {
      year: row.year,
      ebit: ebitBillions,
      interest: interestBillions,
      rawEbit: f?.ebit ?? null,
      rawInterest: normalizedInterest,
      grossMarginPct: grossMargin != null && Number.isFinite(grossMargin) ? grossMargin * 100 : null,
      netMarginPct: netMargin != null && Number.isFinite(netMargin) ? netMargin * 100 : null,
      shortfall: row.current_interest_shortfall ?? (f?.ebit != null && normalizedInterest != null ? f.ebit < normalizedInterest : null),
    }
  })

  const hasEbitInterest = data.some(d => d.ebit != null || d.interest != null)
  const hasMargins = data.some(d => d.grossMarginPct != null || d.netMarginPct != null)

  if (!hasEbitInterest && !hasMargins) {
    return <State title="Chưa có đủ số liệu EBIT, chi phí lãi vay và biên lợi nhuận." />
  }

  return <>
    <div className="detail-grid">
      <div className="company-subchart">
        <h3>EBIT và chi phí lãi vay (tỷ đồng)</h3>
        {hasEbitInterest ? <>
          <LegendRow entries={[
            { label: 'Lợi nhuận trước lãi vay và thuế (EBIT)', color: 'var(--chart-line)' },
            { label: 'Chi phí lãi vay', color: 'var(--risk-high)' },
          ]} />
          <ChartContainer
            {...ebitPointer.containerProps}
            config={{
              ebit: { label: 'EBIT', color: 'var(--chart-line)' },
              interest: { label: 'Chi phí lãi vay', color: 'var(--risk-high)' },
            }}
            className="company-plot"
          >
            <BarChart data={data} margin={margin} accessibilityLayer aria-label="So sánh EBIT và chi phí lãi vay theo năm, tỷ đồng">
              <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
              <XAxis dataKey="year" {...axisProps} minTickGap={14} />
              <YAxis {...axisProps} width={70} tickFormatter={v => compactAxis(Number(v))} />
              <ReferenceLine y={0} stroke="var(--chart-guide)" />
              <ReferenceLine x={selectedYear} stroke="var(--chart-guide)" strokeDasharray="4 4" />
              <Tooltip
                trigger={ebitPointer.trigger}
                filterNull={false}
                cursor={{ fill: 'var(--chart-hover)' }}
                content={({ active, payload }) => {
                  const row = payload?.[0]?.payload as typeof data[number] | undefined
                  if (!active || !row) return null
                  return <div className="chart-tooltip analytics-tooltip" role="status" aria-atomic="true">
                    <strong>Năm {row.year}</strong>
                    <span><span><i style={{ backgroundColor: 'var(--chart-line)' }} aria-hidden />EBIT</span><b>{billion(row.rawEbit)}</b></span>
                    <span><span><i style={{ backgroundColor: 'var(--risk-high)' }} aria-hidden />Chi phí lãi vay</span><b>{billion(row.rawInterest)}</b></span>
                    {row.shortfall != null && <small>{row.shortfall ? 'Dấu hiệu kế toán: EBIT < Chi phí lãi vay' : 'EBIT ≥ Chi phí lãi vay'}</small>}
                  </div>
                }}
              />
              <Bar dataKey="ebit" name="EBIT" fill="var(--chart-line)" maxBarSize={28} shape={SignedBarShape} isAnimationActive={false} />
              <Bar dataKey="interest" name="Chi phí lãi vay" fill="var(--risk-high)" maxBarSize={28} shape={SignedBarShape} isAnimationActive={false} />
            </BarChart>
          </ChartContainer>
        </> : <State title="Chưa có dữ liệu EBIT hoặc chi phí lãi vay." />}
      </div>
      <div className="company-subchart">
        <h3>Biên lợi nhuận (%)</h3>
        {hasMargins ? <>
          <LegendRow entries={[
            { label: 'Biên lợi nhuận gộp', color: 'var(--chart-line)' },
            { label: 'Biên lợi nhuận ròng', color: 'var(--chart-blue)' },
          ]} />
          <ChartContainer
            {...marginPointer.containerProps}
            config={{
              grossMarginPct: { label: 'Biên lợi nhuận gộp', color: 'var(--chart-line)' },
              netMarginPct: { label: 'Biên lợi nhuận ròng', color: 'var(--chart-blue)' },
            }}
            className="company-plot"
          >
            <LineChart data={data} margin={margin} accessibilityLayer aria-label="Diễn biến biên lợi nhuận gộp và ròng theo năm">
              <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
              <XAxis dataKey="year" {...axisProps} minTickGap={14} />
              <YAxis {...axisProps} width={64} tickFormatter={v => `${compactAxis(Number(v))}%`} />
              <ReferenceLine y={0} stroke="var(--chart-guide)" />
              <ReferenceLine x={selectedYear} stroke="var(--chart-guide)" strokeDasharray="4 4" />
              <Tooltip
                trigger={marginPointer.trigger}
                filterNull={false}
                cursor={guideCursor}
                content={({ active, payload }) => {
                  const row = payload?.[0]?.payload as typeof data[number] | undefined
                  if (!active || !row) return null
                  return <div className="chart-tooltip analytics-tooltip" role="status" aria-atomic="true">
                    <strong>Năm {row.year}</strong>
                    <span><span><i style={{ backgroundColor: 'var(--chart-line)' }} aria-hidden />Biên lợi nhuận gộp</span><b>{percent(row.grossMarginPct)}</b></span>
                    <span><span><i style={{ backgroundColor: 'var(--chart-blue)' }} aria-hidden />Biên lợi nhuận ròng</span><b>{percent(row.netMarginPct)}</b></span>
                  </div>
                }}
              />
              <Line type="linear" dataKey="grossMarginPct" stroke="var(--chart-line)" strokeWidth={2.4} dot={{ r: 2.5, fill: 'var(--chart-line)' }} activeDot={{ ...hoverDot, fill: 'var(--chart-line)' }} isAnimationActive={false} />
              <Line type="linear" dataKey="netMarginPct" stroke="var(--chart-blue)" strokeWidth={2.4} dot={{ r: 2.5, fill: 'var(--chart-blue)' }} activeDot={{ ...hoverDot, fill: 'var(--chart-blue)' }} isAnimationActive={false} />
            </LineChart>
          </ChartContainer>
        </> : <State title="Chưa có dữ liệu doanh thu để tính biên lợi nhuận." />}
      </div>
    </div>
    <ChartDisclosure summary="Xem bảng EBIT, chi phí lãi vay và biên lợi nhuận">
      <DataTable
        items={[...data].reverse()}
        rowKey={item => item.year}
        caption="Bảng đối chiếu EBIT, chi phí lãi vay và biên lợi nhuận theo năm"
        columns={[
          { key: 'year', label: 'Năm', className: 'numeric', cell: item => item.year },
          { key: 'ebit', label: 'EBIT', className: 'numeric', cell: item => billion(item.rawEbit) },
          { key: 'interest', label: 'Chi phí lãi vay', className: 'numeric', cell: item => billion(item.rawInterest) },
          { key: 'gross', label: 'Biên lợi nhuận gộp', className: 'numeric', cell: item => percent(item.grossMarginPct) },
          { key: 'net', label: 'Biên lợi nhuận ròng', className: 'numeric', cell: item => percent(item.netMarginPct) },
        ]}
      />
    </ChartDisclosure>
  </>
}

type CompareRatioCompany = {
  ticker: string
  name?: string
  financials?: Schema<'ReportedFinancials'> | null
}

type GroupedBarRow = { key: string; label: string; mobileLabel: string } & Record<string, number | null | string>

export function CompareRatioBarCharts({
  companies,
  year,
}: {
  companies: CompareRatioCompany[]
  year: number
}) {
  const pctPointer = useChartPointer()
  const multPointer = useChartPointer()
  const isMobile = useIsMobile()
  const active = companies.slice(0, COMPANY_COLORS.length)

  const pctMetrics: Array<{ key: string; label: string; mobileLabel: string; read: (f?: Schema<'ReportedFinancials'> | null) => number | null }> = [
    { key: 'gross_margin', label: 'Biên lợi nhuận gộp', mobileLabel: 'Biên gộp', read: f => financialRatio(f?.gross_profit, f?.revenue) },
    { key: 'net_margin', label: 'Biên lợi nhuận ròng', mobileLabel: 'Biên ròng', read: f => financialRatio(f?.net_income, f?.revenue) },
    { key: 'debt_to_assets', label: 'Nợ / Tổng tài sản', mobileLabel: 'Nợ / Tài sản', read: f => financialRatio(f?.liabilities, f?.total_assets) },
  ]
  const multMetrics: Array<{ key: string; label: string; mobileLabel: string; read: (f?: Schema<'ReportedFinancials'> | null) => number | null }> = [
    { key: 'current_ratio', label: 'Thanh toán hiện hành', mobileLabel: 'Hiện hành', read: f => financialRatio(f?.current_assets, f?.current_liabilities) },
    { key: 'revenue_to_assets', label: 'Doanh thu / Tổng tài sản', mobileLabel: 'Doanh thu / TS', read: f => financialRatio(f?.revenue, f?.total_assets) },
  ]

  const pctRows: GroupedBarRow[] = pctMetrics.map(m => {
    const row: GroupedBarRow = { key: m.key, label: m.label, mobileLabel: m.mobileLabel }
    active.forEach((company, idx) => {
      const val = m.read(company.financials)
      row[`c_${idx}`] = val != null && Number.isFinite(val) ? val * 100 : null
    })
    return row
  })

  const multRows: GroupedBarRow[] = multMetrics.map(m => {
    const row: GroupedBarRow = { key: m.key, label: m.label, mobileLabel: m.mobileLabel }
    active.forEach((company, idx) => {
      const val = m.read(company.financials)
      row[`c_${idx}`] = val != null && Number.isFinite(val) ? val : null
    })
    return row
  })

  const hasPctData = pctRows.some(row => active.some((_, idx) => row[`c_${idx}`] != null))
  const hasMultData = multRows.some(row => active.some((_, idx) => row[`c_${idx}`] != null))

  if (!active.length || (!hasPctData && !hasMultData)) {
    return <State title="Chưa có đủ dữ liệu tỷ số tài chính để đối chiếu trong năm này." />
  }

  const config: ChartConfig = Object.fromEntries(
    active.map((company, idx) => [`c_${idx}`, { label: company.ticker, color: COMPANY_COLORS[idx] }]),
  )

  const tableRows = [
    ...pctRows.map(row => ({
      key: row.key,
      label: `${row.label} (%)`,
      cells: active.map((_, idx) => percent(row[`c_${idx}`] as number | null)),
    })),
    ...multRows.map(row => ({
      key: row.key,
      label: `${row.label} (lần)`,
      cells: active.map((_, idx) => {
        const val = row[`c_${idx}`] as number | null
        return val == null ? '—' : `${number(val)} lần`
      }),
    })),
  ]

  return <>
    <LegendRow entries={active.map((company, idx) => ({
      label: company.name && company.name !== company.ticker ? `${company.ticker} · ${company.name}` : company.ticker,
      color: COMPANY_COLORS[idx],
    }))} />
    <div className="detail-grid">
      <div className="company-subchart">
        <h3>Biên lợi nhuận và đòn bẩy (%) · {year}</h3>
        {hasPctData ? <ChartContainer {...pctPointer.containerProps} config={config} className="compare-bar-plot">
          <BarChart data={pctRows} margin={margin} accessibilityLayer aria-label={`So sánh tỷ lệ phần trăm năm ${year}`}>
            <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
            <XAxis dataKey={isMobile ? 'mobileLabel' : 'label'} {...axisProps} interval={0} minTickGap={4} />
            <YAxis {...axisProps} width={64} tickFormatter={v => `${compactAxis(Number(v))}%`} />
            <ReferenceLine y={0} stroke="var(--chart-guide)" />
            <Tooltip
              trigger={pctPointer.trigger}
              filterNull={false}
              cursor={{ fill: 'var(--chart-hover)' }}
              content={({ active: isActive, payload }) => {
                const row = payload?.[0]?.payload as GroupedBarRow | undefined
                if (!isActive || !row) return null
                return <div className="chart-tooltip analytics-tooltip" role="status" aria-atomic="true">
                  <strong>{row.label} ({year})</strong>
                  {active.map((company, idx) => <span key={company.ticker}>
                    <span><i style={{ backgroundColor: COMPANY_COLORS[idx] }} aria-hidden />{company.ticker}</span>
                    <b>{percent(row[`c_${idx}`] as number | null)}</b>
                  </span>)}
                </div>
              }}
            />
            {active.map((company, idx) => <Bar
              key={company.ticker}
              dataKey={`c_${idx}`}
              name={company.ticker}
              fill={COMPANY_COLORS[idx]}
              maxBarSize={28}
              shape={SignedBarShape}
              isAnimationActive={false}
            />)}
          </BarChart>
        </ChartContainer> : <State title="Chưa có dữ liệu biên lợi nhuận và đòn bẩy cho năm này." />}
      </div>
      <div className="company-subchart">
        <h3>Thanh khoản và hiệu suất tài sản (lần) · {year}</h3>
        {hasMultData ? <ChartContainer {...multPointer.containerProps} config={config} className="compare-bar-plot">
          <BarChart data={multRows} margin={margin} accessibilityLayer aria-label={`So sánh hệ số thanh khoản và vòng quay tài sản năm ${year}`}>
            <CartesianGrid vertical={false} stroke="var(--grid)" strokeDasharray="3 4" />
            <XAxis dataKey={isMobile ? 'mobileLabel' : 'label'} {...axisProps} interval={0} minTickGap={4} />
            <YAxis {...axisProps} width={56} tickFormatter={v => compactAxis(Number(v))} />
            <ReferenceLine y={0} stroke="var(--chart-guide)" />
            <Tooltip
              trigger={multPointer.trigger}
              filterNull={false}
              cursor={{ fill: 'var(--chart-hover)' }}
              content={({ active: isActive, payload }) => {
                const row = payload?.[0]?.payload as GroupedBarRow | undefined
                if (!isActive || !row) return null
                return <div className="chart-tooltip analytics-tooltip" role="status" aria-atomic="true">
                  <strong>{row.label} ({year})</strong>
                  {active.map((company, idx) => {
                    const val = row[`c_${idx}`] as number | null
                    return <span key={company.ticker}>
                      <span><i style={{ backgroundColor: COMPANY_COLORS[idx] }} aria-hidden />{company.ticker}</span>
                      <b>{val == null ? '—' : `${number(val)} lần`}</b>
                    </span>
                  })}
                </div>
              }}
            />
            {active.map((company, idx) => <Bar
              key={company.ticker}
              dataKey={`c_${idx}`}
              name={company.ticker}
              fill={COMPANY_COLORS[idx]}
              maxBarSize={28}
              shape={SignedBarShape}
              isAnimationActive={false}
            />)}
          </BarChart>
        </ChartContainer> : <State title="Chưa có dữ liệu thanh khoản và hiệu suất tài sản cho năm này." />}
      </div>
    </div>
    <ChartDisclosure summary="Xem bảng đối chiếu tỷ số sức khỏe tài chính">
      <DataTable
        items={tableRows}
        rowKey={row => row.key}
        caption={`Bảng đối chiếu tỷ số sức khỏe tài chính năm ${year}`}
        columns={[
          { key: 'metric', label: 'Chỉ số', cell: row => row.label },
          ...active.map((company, idx) => ({
            key: company.ticker,
            label: company.ticker,
            className: 'numeric',
            cell: (row: typeof tableRows[number]) => row.cells[idx],
          })),
        ]}
      />
    </ChartDisclosure>
  </>
}
