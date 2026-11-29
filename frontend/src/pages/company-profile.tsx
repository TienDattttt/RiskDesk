import { ArrowsLeftRight, DownloadSimple, Plus } from '@phosphor-icons/react'
import { useState } from 'react'
import { CompanyZTrend, ContributionWaterfall, FinancialBars, billion } from '@/components/analytics-charts'
import { HistoryChart } from '@/components/charts'
import { RiskFactors } from '@/components/risk-factors'
import { ActionButton, CompanyLink, DataTable, Delta, Feedback, LoadState, PageHeading, Panel, RiskBadge, Segmented, SelectField, State } from '@/components/common'
import { ApiError, query, type Schema } from '@/lib/api'
import { useLoad, useTask } from '@/lib/async'
import { companyTypes, financialNames, keyRatios, sameScoreBasis, statementFields, statementNames, yearOverYear, type Amount, type FiscalRow } from '@/lib/financial'
import { billions, downloadBlob, metricLabel, number, percent, score, signed } from '@/lib/format'
import { getFiscalYear, useRoute } from '@/lib/navigation'
import { riskLabels, toCsv } from '@/lib/risk'
import { financialMetrics, metricUnit } from '@/lib/screening'
import { useSession } from '@/lib/session'

const profileTabs = {
  overview: 'Tổng quan',
  financials: 'Báo cáo tài chính',
  risk: 'Dự báo rủi ro',
  peers: 'Đối chiếu doanh nghiệp',
} as const
type ProfileTab = keyof typeof profileTabs
type Statement = keyof typeof statementNames
type CompanyData = Schema<'CompanyAnalytics'>

const overviewAmounts: Amount[] = ['revenue', 'net_income', 'total_assets', 'cfo']

export const companyPath = (ticker: string, year?: number, tab?: ProfileTab) =>
  '#/companies/' + encodeURIComponent(ticker) + query({ year, tab: tab === 'overview' ? undefined : tab })

const companyApi = (ticker: string) => '/api/v1/companies/' + encodeURIComponent(ticker)
const optional = <T,>(request: Promise<T>) => request.catch(error => {
  if (error instanceof ApiError && error.status === 404) return null
  throw error
})

export default function CompanyProfile({ ticker, onTrack }: { ticker: string; onTrack: () => void }) {
  const { session, api, downloadReport } = useSession()
  const { params } = useRoute()
  const requested = getFiscalYear(params.get('year'))
  const section = params.get('tab')
  const tab = section && Object.hasOwn(profileTabs, section) ? section as ProfileTab : 'overview'
  const result = useLoad(ticker, signal => optional(api<CompanyData>(
    '/api/v1/analytics/companies/' + encodeURIComponent(ticker) + '?years=20', { signal },
  )))
  const report = useTask()
  const data = result.data
  const rows = data?.years ?? []
  const year = requested ?? rows.at(-1)?.year
  const current = rows.find(row => row.year === year)
  const previous = rows.find(row => row.year === (year ?? 0) - 1)
  const availableYears = [...new Set([...rows.map(row => row.year), ...(year ? [year] : [])])].sort((a, b) => b - a)
  const company = data?.company

  function exportReport() {
    void report.run(async () => {
      const item = await api<Schema<'ReportCreated'>>('/api/v1/reports/company/' + encodeURIComponent(ticker) + query({ year }), { method: 'POST' })
      await downloadReport(item.report_id)
    }, 'Đã tải báo cáo dự báo PDF.')
  }

  return <div className="page company-workspace">
    <PageHeading title={company?.name || ticker} back="#/companies"
      description={company ? [company.ticker, current?.financials?.exchange ?? company.exchange,
        current?.financials && companyTypes[current.financials.entity_type]].filter(Boolean).join(' · ') : undefined}
      actions={company && <>
        <a className="text-link" href={'#/compare' + query({ companies: ticker, year })}><ArrowsLeftRight size={17} /> So sánh</a>
        {session?.user.role !== 'viewer' && <ActionButton onAction={onTrack}><Plus size={16} /> Theo dõi</ActionButton>}
      </>} />
    {result.loading || result.error ? <Panel title="Hồ sơ doanh nghiệp"><LoadState {...result} /></Panel>
      : !data ? <Panel title="Hồ sơ doanh nghiệp"><State title="Không tìm thấy mã doanh nghiệp.">Quay lại danh mục để tìm theo mã hoặc tên.</State></Panel>
      : <>
        <div className="research-toolbar">
          <nav className="research-tabs" aria-label="Nội dung hồ sơ">
            {Object.entries(profileTabs).map(([key, label]) => <a key={key} aria-current={tab === key ? 'page' : undefined}
              href={companyPath(ticker, requested, key as ProfileTab)}>{label}</a>)}
          </nav>
          {!!availableYears.length && <label className="research-year">Năm tài chính
            <SelectField label="Năm tài chính" value={year ?? ''} onChange={event => { location.hash = companyPath(ticker, Number(event.target.value), tab).slice(1) }}>
              {availableYears.map(value => <option key={value} value={value}>{value}</option>)}
            </SelectField>
          </label>}
        </div>
        {year === undefined || !current ? <Panel title="Dữ liệu doanh nghiệp"><State title={year ? 'Chưa có dữ liệu cho năm ' + year + '.' : 'Chưa có báo cáo tài chính hoặc dự báo.'}>
          {!!rows.length && 'Chọn năm tài chính khác để xem dữ liệu.'}
        </State></Panel> : <>
          {tab === 'overview' && <CompanyOverview ticker={ticker} row={current} previous={previous} />}
          {tab === 'financials' && <Statements ticker={ticker} data={data} row={current} />}
          {tab === 'risk' && <>
            <Feedback {...report} />
            <Forecast ticker={ticker} data={data} row={current} previous={previous}
              onExport={exportReport} exporting={report.busy} />
          </>}
          {tab === 'peers' && <PeerAnalysis ticker={ticker} year={year} />}
        </>}
      </>}
  </div>
}

function CompanyOverview({ ticker, row, previous }: { ticker: string; row: FiscalRow; previous?: FiscalRow }) {
  return <div className="company-overview">
    <Panel title="Tình hình tài chính" description={'Năm ' + row.year + ' · Tỷ đồng'}
      action={<a className="text-link" href={companyPath(ticker, row.year, 'financials')}>Xem báo cáo</a>}>
      {overviewAmounts.some(key => row.financials?.[key] != null) ? <dl className="company-figures">
        {overviewAmounts.map(key => {
          const value = row.financials?.[key]
          const change = yearOverYear(value, previous?.financials?.[key])
          return <div key={key}>
            <dt>{financialNames[key]}</dt><dd>{billions(value)}</dd>
            {change != null && <dd className="figure-context">{signed(change * 100, percent)} so với {row.year - 1}</dd>}
          </div>
        })}
      </dl> : <State title="Chưa có số liệu báo cáo cho năm này." />}
    </Panel>
    <Panel title="Dự báo kiệt quệ tài chính" className="company-signal"
      action={<a className="text-link" href={companyPath(ticker, row.year, 'risk')}>Xem dự báo</a>}>
      <RiskReadout row={row} previous={previous} />
    </Panel>
    <Panel title="Chỉ số tài chính" className="company-ratios"
      action={<a className="text-link" href={companyPath(ticker, row.year, 'peers')}>Đối chiếu theo quy mô</a>}>
      <dl className="company-figures">
        {keyRatios.map(item => <div key={item.key}>
          <dt>{item.label}</dt><dd>{displayRatio(item.value(row.financials), item.unit)}</dd>
        </div>)}
      </dl>
    </Panel>
  </div>
}

function displayRatio(value: number | null | undefined, unit: string) {
  if (value == null) return '—'
  return unit === '%' ? percent(value * 100) : number(value) + (unit ? ' ' + unit : '')
}

function RiskReadout({ row, previous }: { row: FiscalRow; previous?: FiscalRow }) {
  if (row.ml_score == null) return <State title="Chưa có dự báo cho năm này.">Bạn có thể xem báo cáo tài chính hoặc chọn kỳ khác.</State>
  const change = previous?.ml_score != null && sameScoreBasis([row, previous]) ? (row.ml_score - previous.ml_score) * 100 : null
  const smallChange = change != null && change !== 0 && Math.abs(change) < 0.05
  return <div className="risk-readout">
    <div><strong>{score(row.ml_score)}</strong><RiskBadge level={row.risk_level} /></div>
    {smallChange ? <p>Thay đổi dưới 0,1 điểm phần trăm so với {row.year - 1}.</p>
      : change != null && <div><Delta value={change} favorable={change < 0} /><span>so với {row.year - 1}</span></div>}
    <p>Tín hiệu cho năm {row.year + 1}, dựa trên báo cáo năm {row.year}. Điểm càng cao, rủi ro dự báo càng lớn.</p>
  </div>
}

function Statements({ ticker, data, row }: { ticker: string; data: CompanyData; row: FiscalRow }) {
  const [statement, setStatement] = useState<Statement>('earnings')
  const keys = statementFields[statement]
  const year = row.year
  const history = data.years.filter(item => item.year <= year)
  const byYear = new Map(history.map(item => [item.year, item]))
  const recentYears = Array.from({ length: 5 }, (_, index) => year - index)
    .filter(value => value >= (history[0]?.year ?? year))
  const chartRows = [...recentYears].reverse().map(value => byYear.get(value) ?? {
    year: value, financials: null, ml_score: null, risk_level: null, model_version: null,
    altman: { status: 'missing_statements', value: null, zone: null, fields: [], components: [] },
  } satisfies FiscalRow)
  const hasStatements = history.some(item => item.financials != null)

  function exportFinancials() {
    const fields = Object.values(statementFields).flat()
    const file = toCsv([
      ['Mã chứng khoán', 'Năm tài chính', ...fields.map(key => financialNames[key] + ' (VND)')],
      ...history.filter(item => item.financials != null).reverse().map(item => [ticker, item.year, ...fields.map(key => item.financials?.[key] ?? null)]),
    ])
    downloadBlob(new Blob(['\uFEFF', file], { type: 'text/csv;charset=utf-8' }), ticker + '-tai-chinh-' + year + '.csv')
  }

  return <>
    <Panel title="Báo cáo tài chính năm" description="Tỷ đồng · Giữ dấu thu, chi theo báo cáo gốc" className="statement-panel table-panel"
      action={<ActionButton onAction={exportFinancials} disabled={!hasStatements}><DownloadSimple size={16} /> Tải CSV</ActionButton>}>
      <div className="panel-toolbar"><Segmented label="Nhóm báo cáo" value={statement}
        options={Object.entries(statementNames).map(([value, label]) => ({ value: value as Statement, label }))} onChange={setStatement} /></div>
      {hasStatements ? <DataTable items={[...keys]} rowKey={key => key} caption={statementNames[statement] + ', tỷ đồng'} columns={[
        { label: 'Chỉ tiêu', cell: key => <strong>{financialNames[key]}</strong> },
        ...recentYears.map((value, index) => ({
          label: String(value), className: 'numeric', cell: (key: Amount) => {
            const amount = byYear.get(value)?.financials?.[key]
            return index === 0 ? <strong>{billions(amount)}</strong> : billions(amount)
          },
        })),
      ]} /> : <State title="Chưa có số liệu báo cáo trong giai đoạn này." />}
    </Panel>
    {chartRows.some(item => keys.some(key => item.financials?.[key] != null)) &&
      <Panel title={'Diễn biến ' + statementNames[statement].toLocaleLowerCase('vi-VN')}>
        <FinancialBars kind={statement} rows={chartRows} selected={year} />
      </Panel>}
    <p className="analytics-source">Số liệu lấy từ báo cáo tài chính năm.
      {' '}<a href={'https://huggingface.co/datasets/' + data.source.dataset + '/tree/' + data.source.revision} target="_blank" rel="noreferrer">Xem nguồn dữ liệu</a>
    </p>
  </>
}

function Forecast({ ticker, data, row, previous, onExport, exporting }: {
  ticker: string; data: CompanyData; row: FiscalRow; previous?: FiscalRow; onExport: () => void; exporting: boolean
}) {
  const { api } = useSession()
  const breakdown = useLoad(ticker + '/' + row.year, signal => row.ml_score == null ? Promise.resolve(null) :
    optional(api<Schema<'ScoreBreakdown'>>(companyApi(ticker) + '/score-breakdown' + query({ year: row.year }), { signal })))
  const recent = data.years.filter(item => item.year <= row.year && item.year >= row.year - 9)
  const sameBasis = sameScoreBasis(recent)
  const byYear = new Map(recent.map(item => [item.year, item]))
  const trend = Array.from({ length: row.year - (recent[0]?.year ?? row.year) + 1 }, (_, index) => {
    const year = (recent[0]?.year ?? row.year) + index
    const value = byYear.get(year)?.ml_score
    return { year, value: value == null ? null : value * 100 }
  })
  const contributions = breakdown.data?.model_version === row.model_version ? breakdown.data?.contributions ?? [] : []
  const canExplain = contributions.some(item => item.contribution !== 0)
  const cashFlow = row.financials?.cfo
  const netIncome = row.financials?.net_income
  const liquidity = keyRatios.find(item => item.key === 'current_ratio')?.value(row.financials)
  return <>
    <div className="detail-grid">
      <Panel title={'Dự báo kiệt quệ tài chính · ' + row.year} className="company-signal"
        action={row.ml_score != null && <ActionButton disabled={exporting} onAction={onExport}><DownloadSimple size={16} /> Tải PDF</ActionButton>}>
        <RiskReadout row={row} previous={previous} />
      </Panel>
      <Panel title={canExplain || breakdown.loading || breakdown.error ? 'Yếu tố ảnh hưởng đến dự báo' : 'Chỉ tiêu tài chính liên quan'}>
        {breakdown.loading || breakdown.error ? <LoadState {...breakdown} /> : canExplain ? <RiskFactors contributions={contributions} />
          : cashFlow == null && netIncome == null && liquidity == null ? <State title="Chưa có số liệu tài chính để đối chiếu." />
          : <dl className="company-figures">
            <div><dt>Dòng tiền từ kinh doanh</dt><dd>{billion(cashFlow)}</dd></div>
            <div><dt>Lợi nhuận sau thuế</dt><dd>{billion(netIncome)}</dd></div>
            <div><dt>Hệ số thanh toán hiện hành</dt><dd>{displayRatio(liquidity, 'lần')}</dd></div>
          </dl>}
      </Panel>
    </div>
    <Panel title="Lịch sử dự báo" description={sameBasis ? 'Các điểm lịch sử được tính lại từ số liệu đã thu thập.' : 'Cách tính điểm đã thay đổi giữa các kỳ. Xem mức rủi ro theo từng năm.'}>
      {!trend.some(point => point.value != null) ? <State title="Chưa có dự báo trong giai đoạn này." />
        : sameBasis ? <HistoryChart points={trend} label="Lịch sử dự báo kiệt quệ tài chính" valueLabel="Điểm dự báo" />
        : <DataTable items={recent.filter(item => item.ml_score != null).reverse()} rowKey={item => item.year} caption="Lịch sử dự báo" columns={[
          { label: 'Năm tài chính', cell: item => item.year },
          { label: 'Mức rủi ro', cell: item => <RiskBadge level={item.risk_level} /> },
        ]} />}
    </Panel>
    <details className="research-disclosure">
      <summary>Phương pháp và chỉ số tham chiếu</summary>
      <p>Dự báo tập trung vào dấu hiệu lợi nhuận trước lãi vay và thuế thấp hơn chi phí lãi vay trong hai năm liên tiếp. Mức {riskLabels.high.toLocaleLowerCase('vi-VN')} cho biết điểm đã chạm ngưỡng cảnh báo.</p>
      <p>Các năm được ghi theo kỳ báo cáo. Điểm lịch sử được tính lại từ số liệu thu thập được về sau.</p>
      {recent.some(item => item.altman.value != null) ? <>
        <p>Altman Z″ là chỉ số tham chiếu dành cho doanh nghiệp phi tài chính. Các mốc tham chiếu là {number(data.altman.distress_below)} và {number(data.altman.safe_above)}.</p>
        <CompanyZTrend rows={recent} selected={row.year} low={data.altman.distress_below} high={data.altman.safe_above} />
        {row.altman.value != null && <ContributionWaterfall value={row.altman.value} items={row.altman.components} />}
      </> : <p>Chưa có chỉ số Altman Z″ trong giai đoạn này.</p>}
    </details>
  </>
}

function PeerAnalysis({ ticker, year }: { ticker: string; year: number }) {
  const { api } = useSession()
  const [metric, setMetric] = useState('net_margin')
  const result = useLoad(ticker + '/' + year, signal => optional(api<Schema<'PeerComparison'>>(
    companyApi(ticker) + '/peers' + query({ year }), { signal },
  )))
  const trend = useLoad(ticker + '/' + metric, signal => api<Schema<'FinancialTrend'>>(
    companyApi(ticker) + '/financial-trend' + query({ metric, years: 20 }), { signal },
  ))
  const comparison = result.data
  const metrics = financialMetrics.filter(key => comparison?.metrics[key] != null)
  const industry = metrics.some(key => comparison?.metrics[key].industry_average != null)
  const points = (trend.data?.items ?? []).filter(item => item.fiscal_year <= year && item.fiscal_year >= year - 7)
  return <>
    <Panel title="Đối chiếu với doanh nghiệp cùng quy mô" className="table-panel"
      description={comparison ? comparison.peer_count + ' doanh nghiệp cùng sàn và nhóm quy mô tài sản · ' + year : undefined}>
      {result.loading || result.error ? <LoadState {...result} /> : !comparison
        ? <State title="Chưa có dữ liệu đối chiếu cho năm này." /> : <>
          <DataTable items={metrics} rowKey={key => key} caption="Đối chiếu chỉ số tài chính" columns={[
            { label: 'Chỉ số', cell: key => metricLabel(key) },
            { label: ticker, className: 'numeric', cell: key => displayRatio(comparison.metrics[key].value, metricUnit(key)) },
            { label: 'Trung bình nhóm', className: 'numeric', cell: key => displayRatio(comparison.metrics[key].peer_average, metricUnit(key)) },
            ...(industry ? [{ label: 'Trung bình ngành', className: 'numeric', cell: (key: string) => displayRatio(comparison.metrics[key].industry_average, metricUnit(key)) }] : []),
          ]} />
          {!!comparison.peers.length && <div className="peer-shortlist">
            <strong>Doanh nghiệp cùng nhóm</strong>
            <div>{comparison.peers.slice(0, 5).map(peer => <CompanyLink key={peer.ticker} ticker={peer.ticker} details={false} year={year} />)}</div>
            <a className="text-link" href={'#/compare' + query({ companies: [ticker, ...comparison.peers.slice(0, 2).map(peer => peer.ticker)].join(','), year })}>So sánh cùng kỳ</a>
          </div>}
        </>}
    </Panel>
    <Panel title="Xu hướng chỉ số tài chính" action={<SelectField label="Chỉ số tài chính" value={metric} onChange={event => setMetric(event.target.value)}>
      {financialMetrics.map(item => <option key={item} value={item}>{metricLabel(item)}</option>)}
    </SelectField>}>
      {trend.loading || trend.error ? <LoadState {...trend} /> : points.some(item => item.value != null)
        ? <HistoryChart points={points.map(item => ({ year: item.fiscal_year, value: item.value }))} label={metricLabel(metric)}
          valueLabel={metricLabel(metric)} format={value => displayRatio(value, metricUnit(metric))} />
        : <State title="Chưa có dữ liệu cho chỉ số này." />}
    </Panel>
  </>
}
