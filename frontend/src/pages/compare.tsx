import { Copy, DownloadSimple, Info, MagnifyingGlass, Plus, X } from '@phosphor-icons/react'
import { useEffect, useState, type FormEvent } from 'react'
import { MultiCompanyTrendChart, type MultiCompanySeries } from '@/components/charts'
import { ActionButton, CompanyLink, DataTable, Feedback, LoadState, PageHeading, Panel, RiskBadge, Segmented, SelectField, State, type Column } from '@/components/common'
import { AltmanZone, altmanZoneLabels } from '@/components/company/AltmanZone'
import { CompareRatioBarCharts } from '@/components/company/CompanyCharts'
import { isFinancialSector } from '@/components/company/helpers'
import { ScoreDelta } from '@/components/company/ScoreDelta'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ApiError, query, type Schema } from '@/lib/api'
import { useLoad } from '@/lib/async'
import { companyTypes, comparisonTickers, decree155Status, financialNames, financialRatio, keyRatios, maxComparisonCompanies, sameScoreBasis, statementFields, statementNames, yearOverYear, type Amount } from '@/lib/financial'
import { billions, downloadBlob, number, percent, score } from '@/lib/format'
import { getFiscalYear, useRoute } from '@/lib/navigation'
import { riskLabels, toCsv } from '@/lib/risk'
import { useSession } from '@/lib/session'
import '@/styles/company.css'

type ComparedCompany = { ticker: string; data: Schema<'CompanyAnalytics'> | null }
type Cell = { value: number | string | null; label: string }
type Metric = { name: string; read: (company: ComparedCompany, year: number) => Cell }
type TrendMetricKey = 'ml_score' | 'altman_z' | 'revenue' | 'net_income' | 'cfo' | 'debt_to_assets' | 'current_ratio'
type TrendWindow = '5' | '10'

const atYear = (company: ComparedCompany, year: number) => company.data?.years.find(row => row.year === year)
const pivot = (tickers: string[], year?: number) => { location.hash = '/compare' + query({ companies: tickers.join(','), year }) }
const cell = (value: number | null | undefined, unit: 'amount' | '%' | 'lần'): Cell => value == null ? { value: null, label: '—' } : ({
  value: unit === '%' ? value * 100 : value,
  label: unit === 'amount' ? billions(value) : unit === '%' ? percent(value * 100) : number(value) + ' lần',
})
const financialRows = (fields: readonly Amount[]): Metric[] => fields.map(key => ({
  name: financialNames[key],
  read: (company, year) => cell(atYear(company, year)?.financials?.[key], 'amount'),
}))
const overviewFields = ['revenue', 'gross_profit', 'net_income', 'total_assets', 'liabilities', 'equity', 'cfo'] as const
type StatementTab = 'overview' | keyof typeof statementNames
const statementTabs = [{ value: 'overview', label: 'Tóm tắt' } as const,
  ...Object.entries(statementNames).map(([value, label]) => ({ value: value as StatementTab, label }))]

const ratioRows: Metric[] = [
  {
    name: 'Tăng trưởng doanh thu (%)',
    read: (company, year) => cell(yearOverYear(atYear(company, year)?.financials?.revenue, atYear(company, year - 1)?.financials?.revenue), '%'),
  },
  ...keyRatios.map(item => ({
    name: item.label + ' (' + item.unit + ')',
    read: (company: ComparedCompany, year: number) => cell(item.value(atYear(company, year)?.financials), item.unit),
  })),
  {
    name: 'Doanh thu / Tổng tài sản (lần)',
    read: (company, year) => cell(financialRatio(atYear(company, year)?.financials?.revenue, atYear(company, year)?.financials?.total_assets), 'lần'),
  },
]

function companyEntityType(company: ComparedCompany, year?: number) {
  return (year != null ? atYear(company, year)?.financials?.entity_type : undefined)
    ?? company.data?.years.find(row => row.financials?.entity_type)?.financials?.entity_type
}

function companyRegulatoryAtYear(company: ComparedCompany, period: number) {
  const periodRow = atYear(company, period)
  if (periodRow?.regulatory_flags) return periodRow.regulatory_flags
  return period === company.data?.years.at(-1)?.year ? company.data?.regulatory : undefined
}

const trendMetricOptions: ReadonlyArray<{ key: TrendMetricKey; label: string }> = [
  { key: 'ml_score', label: 'Điểm dự báo rủi ro' },
  { key: 'altman_z', label: 'Altman Z″' },
  { key: 'revenue', label: 'Doanh thu thuần (tỷ đồng)' },
  { key: 'net_income', label: 'Lợi nhuận sau thuế (tỷ đồng)' },
  { key: 'cfo', label: 'Dòng tiền kinh doanh (tỷ đồng)' },
  { key: 'debt_to_assets', label: 'Nợ / Tổng tài sản (%)' },
  { key: 'current_ratio', label: 'Hệ số thanh toán hiện hành (lần)' },
]

export default function Compare() {
  const { api } = useSession()
  const [statement, setStatement] = useState<StatementTab>('overview')
  const [trendMetric, setTrendMetric] = useState<TrendMetricKey>('ml_score')
  const [trendWindow, setTrendWindow] = useState<TrendWindow>('10')
  const [copyFeedback, setCopyFeedback] = useState({ error: '', success: '' })
  const { params } = useRoute()
  const tickers = comparisonTickers(params.get('companies') ?? '')
  const requestedYear = getFiscalYear(params.get('year'))
  const selection = tickers.join(',')

  const result = useLoad(selection, signal => Promise.all(tickers.map(async (ticker): Promise<ComparedCompany> => {
    try {
      const data = await api<Schema<'CompanyAnalytics'>>('/api/v1/analytics/companies/' + encodeURIComponent(ticker) + '?years=20', { signal })
      return { ticker, data }
    } catch (error) {
      if (error instanceof ApiError && (error.status === 404 || error.status === 422)) return { ticker, data: null }
      throw error
    }
  })))

  const companies = result.data ?? []
  const valid = companies.filter(company => company.data)
  const periods = [...new Set(companies.flatMap(company => company.data?.years.map(row => row.year) ?? []))].sort((a, b) => b - a)
  const commonYear = periods.find(value => valid.every(company => atYear(company, value)?.financials != null))
  const year = requestedYear ?? commonYear ?? periods[0]
  const available = [...new Set([...periods, ...(year ? [year] : [])])].sort((a, b) => b - a)
  const current = year ? companies.flatMap(company => atYear(company, year) ?? []) : []
  const alignedCurrent = sameScoreBasis(current)
  const dataCount = current.filter(row => row.financials != null).length
  const missing = companies.filter(company => company.data == null).map(company => company.ticker)
  const financialSectorTickers = valid
    .filter(company => isFinancialSector(companyEntityType(company, year)))
    .map(company => ({ ticker: company.ticker, entityType: companyEntityType(company, year)! }))

  const spanYears = Number(trendWindow)
  const trendWindowRows = year != null
    ? valid.flatMap(company => (company.data?.years ?? []).filter(row => row.year <= year && row.year >= year - (spanYears - 1)))
    : []
  const trendScoredRows = trendWindowRows.filter(row => row.ml_score != null)
  const alignedTrend = sameScoreBasis(trendWindowRows)
  const trendModelVersions = new Set(trendScoredRows.flatMap(row => row.model_version ? [row.model_version] : []))
  const singleTrendVersion = alignedTrend && trendModelVersions.size === 1 ? [...trendModelVersions][0] : null
  const activeThreshold = alignedTrend && singleTrendVersion
    ? (trendScoredRows.find(row => row.model_version === singleTrendVersion && row.threshold != null)?.threshold ?? undefined)
    : undefined

  const forecastRows: Metric[] = [
    {
      name: 'Mức rủi ro',
      read: (company, period) => {
        const level = atYear(company, period)?.risk_level
        if (level) return { value: riskLabels[level], label: riskLabels[level] }
        return isFinancialSector(companyEntityType(company, period))
          ? { value: 'Ngoài phạm vi', label: 'Ngoài phạm vi' }
          : { value: null, label: '—' }
      },
    },
    ...(alignedCurrent ? [{
      name: 'Điểm dự báo (0–1)',
      read: (company: ComparedCompany, period: number) => {
        const value = atYear(company, period)?.ml_score
        return { value: value == null ? null : value, label: score(value) }
      },
    }] : []),
    {
      name: 'Altman Z″',
      read: (company, period) => {
        const value = atYear(company, period)?.altman.value
        return { value: value ?? null, label: number(value) }
      },
    },
    {
      name: 'Vùng Altman',
      read: (company, period) => {
        const zone = atYear(company, period)?.altman.zone
        return { value: zone ? altmanZoneLabels[zone] : null, label: zone ? altmanZoneLabels[zone] : '—' }
      },
    },
    {
      name: 'Cảnh báo NĐ 155',
      read: (company, period) => {
        const status = decree155Status(
          companyRegulatoryAtYear(company, period),
          isFinancialSector(companyEntityType(company, period)),
        )
        return { value: status.label, label: status.label }
      },
    },
  ]

  const trendSeries: MultiCompanySeries[] = year != null ? valid.map(company => {
    const windowRows = (company.data?.years ?? []).filter(row => row.year <= year && row.year >= year - (spanYears - 1))
    return {
      ticker: company.ticker,
      name: company.data?.company.name,
      points: windowRows.map(row => {
        const f = row.financials
        let val: number | null = null
        switch (trendMetric) {
          case 'ml_score': val = row.ml_score; break
          case 'altman_z': val = row.altman.value; break
          case 'revenue': val = f?.revenue != null ? f.revenue / 1e9 : null; break
          case 'net_income': val = f?.net_income != null ? f.net_income / 1e9 : null; break
          case 'cfo': val = f?.cfo != null ? f.cfo / 1e9 : null; break
          case 'debt_to_assets': {
            const ratio = financialRatio(f?.liabilities, f?.total_assets)
            val = ratio != null ? ratio * 100 : null
            break
          }
          case 'current_ratio': val = financialRatio(f?.current_assets, f?.current_liabilities); break
        }
        return { year: row.year, value: val }
      }),
    }
  }) : []

  const trendMeta = trendMetricOptions.find(opt => opt.key === trendMetric) ?? trendMetricOptions[0]
  const formatTrendValue = (value: number | null) => {
    if (value == null || !Number.isFinite(value)) return '—'
    switch (trendMetric) {
      case 'ml_score': return score(value)
      case 'altman_z': return number(value)
      case 'revenue':
      case 'net_income':
      case 'cfo': return billions(value * 1e9) + ' tỷ đồng'
      case 'debt_to_assets': return percent(value)
      case 'current_ratio': return number(value) + ' lần'
    }
  }
  const formatTrendTick = (value: number) => {
    switch (trendMetric) {
      case 'ml_score': return score(value)
      case 'debt_to_assets': return number(value) + '%'
      case 'revenue':
      case 'net_income':
      case 'cfo': return billions(value * 1e9)
      default: return number(value)
    }
  }

  async function copyCompareLink() {
    setCopyFeedback({ error: '', success: '' })
    try {
      await navigator.clipboard.writeText(location.href)
      setCopyFeedback({ error: '', success: 'Đã sao chép liên kết so sánh.' })
    } catch {
      setCopyFeedback({ error: 'Trình duyệt không cho phép sao chép tự động. Hãy sao chép liên kết trên thanh địa chỉ.', success: '' })
    }
  }

  function exportComparison() {
    if (year == null || !valid.length) return
    const validTickers = valid.map(company => company.ticker)
    const amounts = financialRows(Object.values(statementFields).flat())
    const rows = toCsv([
      ['Năm tài chính', year],
      ['Chỉ tiêu', ...validTickers],
      ...amounts.map(row => [row.name + ' (VND)', ...valid.map(company => row.read(company, year).value)]),
      ...[...ratioRows, ...forecastRows].map(row => [row.name, ...valid.map(company => row.read(company, year).value)]),
    ])
    downloadBlob(new Blob(['\uFEFF', rows], { type: 'text/csv;charset=utf-8' }), 'so-sanh-' + year + '-' + validTickers.join('-') + '.csv')
  }

  return <div className="page compare-workspace">
    <PageHeading
      title="So sánh doanh nghiệp"
      description="Đối chiếu báo cáo tài chính, xu hướng nhiều năm, Altman Z″ và dự báo rủi ro cạnh nhau."
      actions={valid.length >= 2 && current.length > 0 && <>
        <ActionButton onAction={() => void copyCompareLink()}><Copy size={16} /> Sao chép liên kết so sánh</ActionButton>
        <ActionButton onAction={exportComparison}><DownloadSimple size={16} /> Tải CSV</ActionButton>
      </>}
    />
    <Feedback {...copyFeedback} />
    <p className="company-scope-notice" role="note">
      <Info size={16} aria-hidden />
      <span>
        Điểm dự báo HOSE/HNX phản ánh dấu hiệu kiệt quệ tài chính từ số liệu kế toán quá khứ (lợi nhuận trước lãi vay và thuế — EBIT — thấp hơn chi phí lãi vay trong 2 năm liên tiếp) ở doanh nghiệp phi tài chính, chưa được hiệu chuẩn thành xác suất vỡ nợ và không phải khuyến nghị đầu tư.
      </span>
    </p>
    <Panel title="Chọn doanh nghiệp" description={'Tối đa ' + maxComparisonCompanies + ' mã trên HOSE và HNX.'}
      action={available.length > 0 && <label className="research-year">Năm tài chính
        <SelectField label="Năm tài chính so sánh" value={year ?? ''} onChange={event => pivot(tickers, Number(event.target.value))}>
          {available.map(value => <option key={value} value={value}>{value}</option>)}
        </SelectField>
      </label>}>
      {tickers.length > 0 && <ul className="comparison-selection" aria-label="Doanh nghiệp đã chọn">
        {tickers.map(ticker => <li key={ticker}>
          <strong>{ticker}</strong>
          <Button className="icon-button" variant="ghost" size="icon" aria-label={'Bỏ ' + ticker}
            onClick={() => pivot(tickers.filter(item => item !== ticker), requestedYear)}><X size={15} /></Button>
        </li>)}
      </ul>}
      {tickers.length < maxComparisonCompanies && <CompareSearch key={selection} selected={tickers}
        onAdd={ticker => pivot([...tickers, ticker], requestedYear)} />}
      {missing.length > 0 && <p className="feedback error" role="status">Không tìm thấy mã {missing.join(', ')}. Bạn có thể bỏ mã và tìm theo tên doanh nghiệp.</p>}
    </Panel>
    {tickers.length >= 2 && (result.loading || result.error)
      ? <Panel title="Kết quả so sánh"><LoadState {...result} /></Panel>
      : valid.length < 2
        ? <Panel title="Kết quả so sánh"><State title="Chọn ít nhất hai doanh nghiệp để so sánh." /></Panel>
        : year == null || !current.length
          ? <Panel title="Kết quả so sánh"><State title="Chưa có dữ liệu trong năm đã chọn.">Chọn một năm tài chính khác để xem kết quả.</State></Panel>
          : <>
            {financialSectorTickers.length > 0 && (
              <p className="company-scope-notice" role="note">
                <Info size={16} aria-hidden />
                <span>
                  {financialSectorTickers.map(item => `${item.ticker} (${companyTypes[item.entityType]})`).join(', ')} nằm ngoài phạm vi mô hình phi tài chính nên không có điểm dự báo kiệt quệ và Altman Z″.
                </span>
              </p>
            )}
            <section className="compare-cards" data-count={valid.length} aria-label="Tóm tắt từng doanh nghiệp đang so sánh">
              {valid.map(company => {
                const row = atYear(company, year)
                const prevRow = atYear(company, year - 1)
                const delta = row?.ml_score != null && prevRow?.ml_score != null && sameScoreBasis([row, prevRow])
                  ? row.ml_score - prevRow.ml_score
                  : null
                const zone = row?.altman.zone ?? null
                const financialSector = isFinancialSector(companyEntityType(company, year))
                const regFlag = decree155Status(companyRegulatoryAtYear(company, year), financialSector)
                return <article key={company.ticker} className="compare-card">
                  <div className="compare-card-head">
                    <CompanyLink ticker={company.ticker} year={year} name={company.data?.company.name} />
                    <span className="exchange">{row?.financials?.exchange ?? company.data?.company.exchange}</span>
                  </div>
                  <div className="compare-card-score">
                    <strong>{score(row?.ml_score)}</strong>
                    {financialSector && row?.risk_level == null ? (
                      <Badge
                        variant="outline"
                        className="risk-badge unknown"
                        title="Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính"
                      >
                        <i aria-hidden />Ngoài phạm vi
                      </Badge>
                    ) : (
                      <RiskBadge level={row?.risk_level} />
                    )}
                  </div>
                  <dl className="compare-card-meta">
                    <div>
                      <dt>Thay đổi so với năm trước</dt>
                      <dd><ScoreDelta value={delta} showSmallNote /></dd>
                    </div>
                    <div>
                      <dt>Altman Z″</dt>
                      <dd>
                        <span>{row?.altman.value != null ? number(row.altman.value) : '—'}</span>
                        <AltmanZone zone={zone} />
                      </dd>
                    </div>
                    <div>
                      <dt>Nghị định 155</dt>
                      <dd><span className={'compare-flag ' + regFlag.tone}>{regFlag.label}</span></dd>
                    </div>
                  </dl>
                  <a className="text-link" href={'#/companies/' + encodeURIComponent(company.ticker) + query({ year })}>
                    Mở hồ sơ {company.ticker}
                  </a>
                </article>
              })}
            </section>
            <Panel
              title="Diễn biến nhiều năm"
              description={`So sánh ${valid.length} mã qua tối đa ${spanYears} năm kết thúc năm ${year}.`}
              action={<div className="compare-chart-controls">
                <SelectField label="Chỉ tiêu xu hướng" value={trendMetric} onChange={event => setTrendMetric(event.target.value as TrendMetricKey)}>
                  {trendMetricOptions.map(option => <option key={option.key} value={option.key}>{option.label}</option>)}
                </SelectField>
                <Segmented
                  label="Khoảng lịch sử"
                  value={trendWindow}
                  options={[{ value: '5', label: '5 năm' }, { value: '10', label: '10 năm' }]}
                  onChange={setTrendWindow}
                />
              </div>}
            >
              {trendMetric === 'ml_score' && !alignedTrend && (
                <p className="field-hint">
                  Lưu ý: Điểm dự báo giữa các mã hoặc các năm trong giai đoạn {spanYears} năm không dùng cùng phiên bản mô hình; ngưỡng cảnh báo được ẩn để tránh đối chiếu sai cơ sở.
                </p>
              )}
              <MultiCompanyTrendChart
                series={trendSeries}
                metricLabel={trendMeta.label}
                formatValue={formatTrendValue}
                formatTick={formatTrendTick}
                reference={trendMetric === 'ml_score' && alignedTrend && activeThreshold != null ? { value: activeThreshold, label: 'Ngưỡng cảnh báo' } : undefined}
                selectedYear={year}
              />
            </Panel>
            <Panel
              title={'Đối chiếu tỷ số sức khỏe tài chính · ' + year}
              description="Tỷ lệ lợi nhuận, đòn bẩy (%) và khả năng thanh khoản, hiệu suất tài sản (lần)."
            >
              <CompareRatioBarCharts
                companies={valid.map(company => ({
                  ticker: company.ticker,
                  name: company.data?.company.name,
                  financials: atYear(company, year)?.financials,
                }))}
                year={year}
              />
            </Panel>
            <Panel title={'Số liệu tài chính năm ' + year} description={'Tỷ đồng · Có báo cáo của ' + dataCount + '/' + valid.length + ' doanh nghiệp'}
              className="comparison-table table-panel">
              <div className="panel-toolbar"><Segmented label="Nhóm báo cáo so sánh" options={statementTabs} value={statement} onChange={setStatement} /></div>
              <p className="field-hint comparison-scroll-hint">Vuốt bảng sang trái để xem các mã còn lại.</p>
              <CompareTable caption="So sánh báo cáo tài chính theo năm, tỷ đồng"
                metrics={financialRows(statement === 'overview' ? overviewFields : statementFields[statement])} companies={valid} year={year} />
            </Panel>
            <Panel title="Chỉ số tài chính, Altman Z″ và dự báo rủi ro"
              description={alignedCurrent ? undefined : 'Điểm dự báo được tính theo các phương pháp khác nhau. Bảng hiển thị mức rủi ro, Altman Z″ và cờ NĐ 155.'}
              className="comparison-table table-panel">
              <CompareTable caption="So sánh chỉ số tài chính, Altman Z″ và dự báo rủi ro" metrics={[...ratioRows, ...forecastRows]}
                companies={valid} year={year} showRiskBadges />
            </Panel>
          </>}
  </div>
}

function CompareTable({ companies, metrics, year, caption, showRiskBadges }: {
  companies: ComparedCompany[]; metrics: Metric[]; year: number; caption: string; showRiskBadges?: boolean
}) {
  const columns: Column<Metric>[] = [
    { label: 'Chỉ tiêu', cell: row => <strong>{row.name}</strong> },
    ...companies.map(company => ({
      key: company.ticker,
      label: company.data ? <CompanyLink ticker={company.ticker} year={year} name={company.data.company.name} /> : company.ticker,
      className: 'numeric',
      cell: (row: Metric) => {
        if (showRiskBadges && row.name === 'Mức rủi ro') {
          const level = atYear(company, year)?.risk_level
          if (!level && isFinancialSector(companyEntityType(company, year))) {
            return <Badge variant="outline" className="risk-badge unknown" title="Ngân hàng / Chứng khoán / Bảo hiểm — ngoài phạm vi mô hình phi tài chính">
              <i aria-hidden />Ngoài phạm vi
            </Badge>
          }
          return <RiskBadge level={level} />
        }
        if (showRiskBadges && row.name === 'Vùng Altman') {
          return <AltmanZone zone={atYear(company, year)?.altman.zone ?? null} />
        }
        if (showRiskBadges && row.name === 'Cảnh báo NĐ 155') {
          const flag = decree155Status(
            companyRegulatoryAtYear(company, year),
            isFinancialSector(companyEntityType(company, year)),
          )
          return <span className={'compare-flag ' + flag.tone}>{flag.label}</span>
        }
        return row.read(company, year).label
      },
    })),
  ]
  return <DataTable items={metrics} rowKey={row => row.name} columns={columns} caption={caption} />
}

function CompareSearch({ selected, onAdd }: { selected: string[]; onAdd: (ticker: string) => void }) {
  const { api } = useSession()
  const [input, setInput] = useState('')
  const [search, setSearch] = useState('')
  useEffect(() => {
    const timer = window.setTimeout(() => setSearch(input.trim()), 220)
    return () => window.clearTimeout(timer)
  }, [input])
  const result = useLoad(search, async signal => search ? (await api<Schema<'CompanyList'>>(
    '/api/v1/companies' + query({ search, page_size: 8 }), { signal },
  )).items : [])
  const matches = (result.data ?? []).filter(item => !selected.includes(item.ticker))
  const best = search === input.trim() ? matches.find(item => item.ticker === search.toUpperCase()) ?? (matches.length === 1 ? matches[0] : undefined) : undefined

  function add(event: FormEvent) {
    event.preventDefault()
    if (best) onAdd(best.ticker)
  }

  return <>
    <form className="inline-actions wrap" onSubmit={add}>
      <div className="search-input"><MagnifyingGlass size={18} aria-hidden />
        <Input aria-label="Tìm doanh nghiệp để so sánh" placeholder="Nhập mã hoặc tên doanh nghiệp" value={input} maxLength={120} onChange={event => setInput(event.target.value)} />
      </div>
      <Button className="desk-button" type="submit" disabled={!best}><Plus size={16} /> Thêm mã</Button>
    </form>
    {search && search === input.trim() && (result.loading || result.error ? <LoadState {...result} /> : matches.length ? <ul className="analytics-company-options">
      {matches.map(item => <li key={item.ticker}><Button variant="outline" className="desk-button"
        onClick={() => onAdd(item.ticker)}><strong>{item.ticker}</strong>{item.name !== item.ticker && <span>{item.name}</span>}<small>{item.exchange}</small></Button></li>)}
    </ul> : <p className="field-hint" role="status">{result.data?.length ? 'Doanh nghiệp tìm thấy đã được chọn.' : 'Không tìm thấy doanh nghiệp phù hợp.'}</p>)}
  </>
}
